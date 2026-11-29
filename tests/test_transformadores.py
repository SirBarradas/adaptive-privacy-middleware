"""Testes dos transformadores de privacidade (Fase 3, tarefa 11)."""

from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from middleware.app import criar_app as criar_middleware_app
from middleware.politicas import ErroPolitica, carregar_politicas
from middleware.transformadores import (
    agregar_registos,
    generalizar,
    manter,
    mascarar,
    omitir,
    pseudonimizar,
)
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32


def test_manter_e_omitir():
    assert manter("Lisboa") == "Lisboa"
    assert manter(123.45) == 123.45
    assert omitir("segredo") is None


def test_mascarar_email_e_nif():
    assert (
        mascarar("joao.silva@exemplo.pt", manter_inicio=1, manter_dominio=True)
        == "j*********@exemplo.pt"
    )
    assert (
        mascarar("a@exemplo.pt", manter_inicio=1, manter_dominio=True)
        == "a***@exemplo.pt"
    )
    assert mascarar("123458905", manter_fim=4) == "*****8905"
    assert mascarar("123", manter_fim=4) == "***"
    assert mascarar(None, manter_fim=4) is None


def test_generalizar_ano_e_cp4():
    assert generalizar("1987-05-12", "ano") == "1987"
    assert generalizar("1050-123", "cp4") == "1050"
    assert generalizar(None, "ano") is None

    with pytest.raises(ErroPolitica):
        generalizar("data-invalida", "ano")

    with pytest.raises(ErroPolitica):
        generalizar("123", "cp4")

    with pytest.raises(ErroPolitica):
        generalizar("1987-05-12", "decada")


def test_pseudonimizar_hmac_deterministico_e_fail_closed():
    p1 = pseudonimizar(42, CHAVE_PSEUDONIMO)
    p2 = pseudonimizar(42, CHAVE_PSEUDONIMO)
    p_outro_id = pseudonimizar(43, CHAVE_PSEUDONIMO)
    p_outra_chave = pseudonimizar(42, "outra-chave")

    assert p1 == p2
    assert len(p1) == 16
    assert p1 != "42"
    assert p1 != p_outro_id
    assert p1 != p_outra_chave
    assert pseudonimizar(None, CHAVE_PSEUDONIMO) is None

    with pytest.raises(ErroPolitica):
        pseudonimizar(42, "")


def test_agregar_registos_respeita_k_min():
    motor = carregar_politicas()
    politica_publico = motor.obter_politica("clientes", "publico")

    # Lisboa tem 5 registos (>= k_min=5), Porto tem 2 (< k_min=5)
    registos = [
        {"distrito": "Lisboa", "data_nasc": "2000-01-01", "saldo": 100.0},
        {"distrito": "Lisboa", "data_nasc": "2001-01-01", "saldo": 200.0},
        {"distrito": "Lisboa", "data_nasc": "2002-01-01", "saldo": 300.0},
        {"distrito": "Lisboa", "data_nasc": "2003-01-01", "saldo": 400.0},
        {"distrito": "Lisboa", "data_nasc": "2004-01-01", "saldo": 500.0},
        {"distrito": "Porto", "data_nasc": "1950-01-01", "saldo": 9999.0},
        {"distrito": "Porto", "data_nasc": "1951-01-01", "saldo": 9999.0},
    ]

    resultado = agregar_registos(
        registos, politica_publico, data_referencia=date(2026, 1, 1)
    )

    assert resultado["clientes_por_distrito"] == {"Lisboa": 5}
    assert "Porto" not in resultado["clientes_por_distrito"]
    assert resultado["saldo_medio_por_distrito"] == {"Lisboa": 300.0}
    assert "Porto" not in resultado["saldo_medio_por_distrito"]
    assert resultado["clientes_por_faixa_etaria"] == {"18-29": 5}
    assert "65+" not in resultado["clientes_por_faixa_etaria"]


def _cliente_integrado(
    n_registos: int = 50,
    pseudonim_key: str = CHAVE_PSEUDONIMO,
) -> TestClient:
    backend = criar_backend_app(n=n_registos, chave=CHAVE_BACKEND)
    middleware = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=pseudonim_key,
        transport=httpx.ASGITransport(app=backend),
    )
    return TestClient(middleware)


def test_perfis_recebem_transformacoes_esperadas_na_api():
    http = _cliente_integrado(n_registos=50)

    # Administrador: todos os campos originais
    tok_admin = gerar_token("administrador", SEGREDO)
    r_admin = http.get("/clientes/1", headers={"Authorization": f"Bearer {tok_admin}"})
    assert r_admin.status_code == 200
    d_admin = r_admin.json()
    assert d_admin["id"] == 1
    assert "nome" in d_admin and "morada" in d_admin
    assert "@" in d_admin["email"] and not d_admin["email"].startswith(
        d_admin["email"][0] + "***"
    )

    # Analista: id pseudonimizado, nome/morada omitidos, email/nif mascarados, data_nasc/cp4 generalizados
    tok_analista = gerar_token("analista", SEGREDO)
    r_analista = http.get(
        "/clientes/1", headers={"Authorization": f"Bearer {tok_analista}"}
    )
    assert r_analista.status_code == 200
    d_analista = r_analista.json()
    assert d_analista["id"] == pseudonimizar(1, CHAVE_PSEUDONIMO)
    assert "nome" not in d_analista
    assert "morada" not in d_analista
    assert "*" in d_analista["email"] and d_analista["email"].endswith("@exemplo.pt")
    assert d_analista["nif"].startswith("*****") and len(d_analista["nif"]) == 9
    assert len(d_analista["data_nasc"]) == 4 and d_analista["data_nasc"].isdigit()
    assert (
        len(d_analista["codigo_postal"]) == 4 and d_analista["codigo_postal"].isdigit()
    )
    assert d_analista["concelho"] == d_admin["concelho"]
    assert d_analista["distrito"] == d_admin["distrito"]
    assert d_analista["saldo"] == d_admin["saldo"]

    # Público: apenas agregações com contagem >= k_min (5) em /clientes; 403 em /clientes/1
    tok_publico = gerar_token("publico", SEGREDO)
    r_publico_lista = http.get(
        "/clientes", headers={"Authorization": f"Bearer {tok_publico}"}
    )
    assert r_publico_lista.status_code == 200
    d_publico = r_publico_lista.json()
    assert set(d_publico) == {
        "clientes_por_distrito",
        "clientes_por_faixa_etaria",
        "saldo_medio_por_distrito",
    }
    assert all(v >= 5 for v in d_publico["clientes_por_distrito"].values())
    assert all(v >= 5 for v in d_publico["clientes_por_faixa_etaria"].values())

    r_publico_item = http.get(
        "/clientes/1", headers={"Authorization": f"Bearer {tok_publico}"}
    )
    assert r_publico_item.status_code == 403


def test_pseudonimizar_sem_chave_falha_fechado_na_api(monkeypatch):
    monkeypatch.delenv("PSEUDONIM_KEY", raising=False)
    http = _cliente_integrado(n_registos=5, pseudonim_key="")
    tok_analista = gerar_token("analista", SEGREDO)

    resposta = http.get(
        "/clientes/1", headers={"Authorization": f"Bearer {tok_analista}"}
    )
    assert resposta.status_code == 403
    assert resposta.json() == {"erro": "Proibido"}
