"""Testes de segurança ponta a ponta (Fase 5, tarefa 17).

Complementam os testes unitários da Fase 3 com cenários de ataque e
garantias verificadas através da API completa (middleware + backend).
"""

import json
import logging

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from backend.dados import gerar_clientes
from middleware.app import criar_app as criar_middleware_app
from middleware.auth import ALGORITMO, AUDIENCE, ISSUER
from middleware.encaminhamento import BACKEND_URL_POR_DEFEITO
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32

AGREGACOES_PUBLICO = {
    "clientes_por_distrito",
    "clientes_por_faixa_etaria",
    "saldo_medio_por_distrito",
}

# Únicas chaves que um registo de log de métricas pode conter (metadados, sem PII).
CHAVES_LOG_PERMITIDAS = {
    "timestamp", "perfil", "recurso", "caminho", "status_code", "latencia_ms",
    "s_orig", "s_trans", "delta_d", "risco", "variante", "utilidade",
    "h_orig", "h_trans",
}


def _cliente_integrado(n_registos: int = 30) -> TestClient:
    backend = criar_backend_app(n=n_registos, chave=CHAVE_BACKEND)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.ASGITransport(app=backend),
    )
    return TestClient(app)


def _cliente_mock(dados) -> TestClient:
    async def responder(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=dados)

    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.MockTransport(responder),
    )
    return TestClient(app)


def _cabecalho(perfil: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {gerar_token(perfil, SEGREDO)}"}


# --- Escalada de privilégios: o perfil vem só do token -------------------------

def test_perfil_forjado_no_pedido_nao_altera_resposta_publico():
    http = _cliente_integrado()
    cabecalhos = {
        **_cabecalho("publico"),
        "X-Perfil": "administrador",
        "perfil": "administrador",
    }

    lista = http.get("/clientes?perfil=administrador", headers=cabecalhos)
    assert lista.status_code == 200
    assert set(lista.json()) == AGREGACOES_PUBLICO

    item = http.get("/clientes/1?perfil=administrador", headers=cabecalhos)
    assert item.status_code == 403


def test_perfil_forjado_no_pedido_nao_altera_resposta_analista():
    http = _cliente_integrado()
    cabecalhos = {**_cabecalho("analista"), "X-Perfil": "administrador"}
    resposta = http.get("/clientes/1?perfil=administrador", headers=cabecalhos)
    assert resposta.status_code == 200
    assert "nome" not in resposta.json()
    assert "morada" not in resposta.json()


def test_token_assinado_com_outro_segredo_e_perfil_administrador_rejeitado():
    token = jwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "atacante", "perfil": "administrador",
         "exp": 4102444800},
        "segredo-do-atacante-" + "z" * 32,
        algorithm=ALGORITMO,
    )
    resposta = _cliente_integrado().get(
        "/clientes", headers={"Authorization": f"Bearer {token}"}
    )
    assert resposta.status_code == 401
    assert resposta.json() == {"erro": "Não autorizado"}


# --- Agregação: grupos abaixo de k_min não são divulgados ----------------------

def test_agregacao_via_api_suprime_grupos_abaixo_de_k():
    registos = [
        {"id": i, "distrito": "Lisboa", "data_nasc": "1990-06-01", "saldo": 100.0 * i}
        for i in range(1, 6)
    ] + [
        {"id": 90, "distrito": "Bragança", "data_nasc": "1940-01-01", "saldo": 987654.32},
        {"id": 91, "distrito": "Bragança", "data_nasc": "1941-01-01", "saldo": 123456.78},
    ]
    resposta = _cliente_mock(registos).get("/clientes", headers=_cabecalho("publico"))

    assert resposta.status_code == 200
    dados = resposta.json()
    assert dados["clientes_por_distrito"] == {"Lisboa": 5}
    assert dados["saldo_medio_por_distrito"] == {"Lisboa": 300.0}
    assert "Bragança" not in resposta.text
    assert "987654" not in resposta.text
    assert "65+" not in dados["clientes_por_faixa_etaria"]


def test_agregacao_via_api_todos_grupos_pequenos_devolve_vazio():
    registos = [
        {"id": i, "distrito": f"D{i}", "data_nasc": "1990-06-01", "saldo": 10.0}
        for i in range(4)
    ]
    resposta = _cliente_mock(registos).get("/clientes", headers=_cabecalho("publico"))
    assert resposta.status_code == 200
    assert resposta.json() == {
        "clientes_por_distrito": {},
        "clientes_por_faixa_etaria": {},
        "saldo_medio_por_distrito": {},
    }


# --- Fail-closed: nunca devolver dados parciais ou o payload original ----------

def test_falha_a_meio_da_lista_nao_devolve_dados_parciais():
    validos = gerar_clientes(3)
    invalido = dict(validos[1], data_nasc="nao-e-uma-data")
    resposta = _cliente_mock([validos[0], invalido, validos[2]]).get(
        "/clientes", headers=_cabecalho("analista")
    )
    assert resposta.status_code == 403
    assert resposta.json() == {"erro": "Proibido"}
    for cliente in validos:
        assert cliente["email"] not in resposta.text
        assert cliente["distrito"] not in resposta.text


# --- Logs sem dados pessoais ----------------------------------------------------

def test_logs_nao_contem_dados_pessoais(caplog):
    http = _cliente_integrado(n_registos=30)
    originais = gerar_clientes(30)
    token_perfil_invalido = jwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "x", "perfil": "root", "exp": 4102444800},
        SEGREDO,
        algorithm=ALGORITMO,
    )

    with caplog.at_level(logging.INFO, logger="middleware.metricas"):
        for perfil in ("administrador", "analista", "publico"):
            http.get("/clientes", headers=_cabecalho(perfil))
            http.get("/clientes/3", headers=_cabecalho(perfil))
        http.get("/clientes/9999", headers=_cabecalho("administrador"))  # 404
        http.get("/clientes")  # 401
        http.get("/clientes", headers={"Authorization": f"Bearer {token_perfil_invalido}"})  # 403

    mensagens = [r.getMessage() for r in caplog.records if r.name == "middleware.metricas"]
    assert len(mensagens) == 9

    for mensagem in mensagens:
        registo = json.loads(mensagem)
        assert set(registo) <= CHAVES_LOG_PERMITIDAS

    texto = "\n".join(mensagens)
    for cliente in originais:
        for campo in ("nome", "email", "nif", "morada"):
            assert cliente[campo] not in texto
    assert "Bearer" not in texto and "eyJ" not in texto  # tokens nunca registados


def test_access_log_do_uvicorn_desligado_no_middleware():
    # O access log regista o IP de origem do cliente, que é dado pessoal.
    import inspect

    import middleware.app as modulo_middleware

    assert "access_log=False" in inspect.getsource(modulo_middleware)


# --- Backend inacessível diretamente --------------------------------------------

def test_backend_rejeita_jwt_valido_sem_chave_partilhada():
    backend = TestClient(criar_backend_app(n=5, chave=CHAVE_BACKEND))
    for caminho in ("/clientes", "/clientes/1"):
        resposta = backend.get(caminho, headers=_cabecalho("administrador"))
        assert resposta.status_code == 401
        assert resposta.json() == {"erro": "Não autorizado"}


@pytest.mark.parametrize("chave", ["", "chave-errada", CHAVE_BACKEND[:-1]])
def test_backend_rejeita_chave_partilhada_errada(chave):
    backend = TestClient(criar_backend_app(n=5, chave=CHAVE_BACKEND))
    resposta = backend.get("/clientes", headers={"X-Backend-Key": chave})
    assert resposta.status_code == 401


def test_backend_e_middleware_usam_apenas_interface_local_por_defeito():
    import inspect

    import backend.app as modulo_backend

    assert BACKEND_URL_POR_DEFEITO.startswith("http://127.0.0.1:")
    assert '"BACKEND_HOST", "127.0.0.1"' in inspect.getsource(modulo_backend)
