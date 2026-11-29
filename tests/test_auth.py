"""Testes de autenticação e identificação do perfil (Fase 3, tarefa 8)."""

import base64
import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from middleware.app import criar_app
from middleware.auth import ALGORITMO, AUDIENCE, ISSUER, validar_token
from scripts.gerar_token import UTILIZADORES, gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32


def _criar_app_com_rota_eco(chamadas_backend: list[str] | None = None):
    """Cria a app do middleware e adiciona uma rota de teste para inspecionar identidade."""
    app = criar_app(jwt_secret=SEGREDO, backend_key=CHAVE_BACKEND)

    @app.get("/_teste/identidade")
    def ver_identidade(request: Request):
        if chamadas_backend is not None:
            chamadas_backend.append("chamado")
        identidade = request.state.identidade
        return {"sub": identidade.sub, "perfil": identidade.perfil}

    return app


def _codificar_b64url(dados: dict) -> str:
    bruto = json.dumps(dados, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(bruto).rstrip(b"=").decode()


@pytest.mark.parametrize("perfil", ["administrador", "analista", "publico"])
def test_tokens_validos_extraem_perfil(perfil):
    token = gerar_token(perfil, SEGREDO)
    http = TestClient(_criar_app_com_rota_eco())

    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resposta.status_code == 200
    assert resposta.json() == {"sub": UTILIZADORES[perfil], "perfil": perfil}


def test_ignora_perfil_em_parametro_ou_cabecalho():
    token_publico = gerar_token("publico", SEGREDO)
    http = TestClient(_criar_app_com_rota_eco())

    resposta = http.get(
        "/_teste/identidade?perfil=administrador",
        headers={
            "Authorization": f"Bearer {token_publico}",
            "X-Perfil": "administrador",
            "perfil": "administrador",
        },
    )
    assert resposta.status_code == 200
    assert resposta.json()["perfil"] == "publico"


def test_sem_cabecalho_authorization():
    chamadas: list[str] = []
    http = TestClient(_criar_app_com_rota_eco(chamadas))

    resposta = http.get("/_teste/identidade")
    assert resposta.status_code == 401
    assert resposta.json() == {"erro": "Não autorizado"}
    assert resposta.headers["content-type"] == "application/json; charset=utf-8"
    assert chamadas == []


@pytest.mark.parametrize(
    "cabecalho",
    [
        pytest.param("Basic dXNlcjpwYXNz", id="esquema_errado"),
        pytest.param("Bearer", id="sem_token"),
        pytest.param("Bearer   ", id="espacos"),
        pytest.param("token-sem-bearer", id="sem_bearer"),
        pytest.param("Bearer um dois", id="partes_a_mais"),
    ],
)
def test_cabecalho_authorization_mal_formado(cabecalho):
    chamadas: list[str] = []
    http = TestClient(_criar_app_com_rota_eco(chamadas))

    resposta = http.get("/_teste/identidade", headers={"Authorization": cabecalho})
    assert resposta.status_code == 401
    assert chamadas == []


def test_token_mal_formado():
    chamadas: list[str] = []
    http = TestClient(_criar_app_com_rota_eco(chamadas))

    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": "Bearer isto.nao.e.um.jwt"},
    )
    assert resposta.status_code == 401
    assert chamadas == []


def test_assinatura_invalida():
    chamadas: list[str] = []
    token_outro_segredo = gerar_token("administrador", "outro-segredo-" + "z" * 32)
    http = TestClient(_criar_app_com_rota_eco(chamadas))

    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": f"Bearer {token_outro_segredo}"},
    )
    assert resposta.status_code == 401
    assert chamadas == []


def test_token_expirado():
    chamadas: list[str] = []
    token_expirado = gerar_token("analista", SEGREDO, minutos=-5)
    http = TestClient(_criar_app_com_rota_eco(chamadas))

    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": f"Bearer {token_expirado}"},
    )
    assert resposta.status_code == 401
    assert chamadas == []


def test_payload_adulterado():
    chamadas: list[str] = []
    token = gerar_token("publico", SEGREDO)
    cabecalho_b64, payload_b64, assinatura_b64 = token.split(".")
    payload = json.loads(
        base64.urlsafe_b64decode(payload_b64 + "=" * (-len(payload_b64) % 4))
    )
    payload["perfil"] = "administrador"
    token_adulterado = f"{cabecalho_b64}.{_codificar_b64url(payload)}.{assinatura_b64}"

    http = TestClient(_criar_app_com_rota_eco(chamadas))
    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": f"Bearer {token_adulterado}"},
    )
    assert resposta.status_code == 401
    assert chamadas == []


def test_algoritmo_none_rejeitado():
    chamadas: list[str] = []
    agora = datetime.now(timezone.utc)
    payload = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "admin01",
        "perfil": "administrador",
        "iat": int(agora.timestamp()),
        "exp": int((agora + timedelta(minutes=60)).timestamp()),
    }
    token_none = f"{_codificar_b64url({'alg': 'none', 'typ': 'JWT'})}.{_codificar_b64url(payload)}."

    http = TestClient(_criar_app_com_rota_eco(chamadas))
    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": f"Bearer {token_none}"},
    )
    assert resposta.status_code == 401
    assert chamadas == []


@pytest.mark.parametrize(
    "claims_extra",
    [
        pytest.param({"iss": "outro-idp"}, id="iss_errado"),
        pytest.param({"aud": "outro-servico"}, id="aud_errado"),
        pytest.param({"sub": ""}, id="sub_vazio"),
    ],
)
def test_claims_obrigatorios_invalidos(claims_extra):
    chamadas: list[str] = []
    agora = datetime.now(timezone.utc)
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "analista01",
        "perfil": "analista",
        "iat": agora,
        "exp": agora + timedelta(minutes=60),
        **claims_extra,
    }
    token = jwt.encode(claims, SEGREDO, algorithm=ALGORITMO)

    http = TestClient(_criar_app_com_rota_eco(chamadas))
    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resposta.status_code == 401
    assert chamadas == []


@pytest.mark.parametrize(
    "claims_perfil",
    [
        pytest.param({}, id="sem_perfil"),
        pytest.param({"perfil": "superadmin"}, id="perfil_desconhecido"),
        pytest.param({"perfil": 123}, id="perfil_nao_string"),
    ],
)
def test_token_valido_sem_perfil_valido_devolve_403(claims_perfil):
    chamadas: list[str] = []
    agora = datetime.now(timezone.utc)
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": "utilizador01",
        "iat": agora,
        "exp": agora + timedelta(minutes=60),
        **claims_perfil,
    }
    token = jwt.encode(claims, SEGREDO, algorithm=ALGORITMO)

    http = TestClient(_criar_app_com_rota_eco(chamadas))
    resposta = http.get(
        "/_teste/identidade",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resposta.status_code == 403
    assert resposta.json() == {"erro": "Proibido"}
    assert resposta.headers["content-type"] == "application/json; charset=utf-8"
    assert chamadas == []


def test_nao_arranca_sem_jwt_secret(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(RuntimeError):
        criar_app()


def test_validar_token_rejeita_segredo_vazio():
    token = gerar_token("analista", SEGREDO)
    with pytest.raises(ValueError):
        validar_token(token, "")
