"""Contrato exato da resposta por perfil (Fase 5, tarefa 17).

Verifica, campo a campo e valor a valor, que cada perfil recebe exatamente
os campos e transformações previstos em ``policies/politicas.yaml``.
"""

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from backend.dados import gerar_clientes
from middleware.app import criar_app as criar_middleware_app
from middleware.politicas import carregar_politicas
from middleware.transformadores import (
    agregar_registos,
    generalizar,
    mascarar,
    pseudonimizar,
)
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32
N_REGISTOS = 50

CAMPOS_ADMINISTRADOR = {
    "id", "nome", "email", "nif", "data_nasc", "morada",
    "codigo_postal", "concelho", "distrito", "saldo",
}
CAMPOS_ANALISTA = {
    "id", "email", "nif", "data_nasc", "codigo_postal",
    "concelho", "distrito", "saldo",
}
AGREGACOES_PUBLICO = {
    "clientes_por_distrito",
    "clientes_por_faixa_etaria",
    "saldo_medio_por_distrito",
}


def _cliente_integrado(n_registos: int = N_REGISTOS) -> TestClient:
    # Contrato da política normal: o componente adaptativo (R(t)) é testado
    # em tests/test_risco.py. Explícito porque o fixture tem scope de módulo.
    backend = criar_backend_app(n=n_registos, chave=CHAVE_BACKEND)
    middleware = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.ASGITransport(app=backend),
        risco_ativo=False,
    )
    return TestClient(middleware)


def _cabecalho(perfil: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {gerar_token(perfil, SEGREDO)}"}


def _esperado_analista(cliente: dict) -> dict:
    return {
        "id": pseudonimizar(cliente["id"], CHAVE_PSEUDONIMO),
        "email": mascarar(cliente["email"], manter_inicio=1, manter_dominio=True),
        "nif": mascarar(cliente["nif"], manter_fim=4),
        "data_nasc": generalizar(cliente["data_nasc"], "ano"),
        "codigo_postal": generalizar(cliente["codigo_postal"], "cp4"),
        "concelho": cliente["concelho"],
        "distrito": cliente["distrito"],
        "saldo": cliente["saldo"],
    }


@pytest.fixture(scope="module")
def http() -> TestClient:
    return _cliente_integrado()


@pytest.fixture(scope="module")
def originais() -> list[dict]:
    return gerar_clientes(N_REGISTOS)


def test_administrador_lista_igual_ao_backend(http, originais):
    resposta = http.get("/clientes", headers=_cabecalho("administrador"))
    assert resposta.status_code == 200
    dados = resposta.json()
    assert len(dados) == N_REGISTOS
    assert all(set(r) == CAMPOS_ADMINISTRADOR for r in dados)
    assert dados == originais


def test_administrador_item_igual_ao_backend(http, originais):
    resposta = http.get("/clientes/7", headers=_cabecalho("administrador"))
    assert resposta.status_code == 200
    assert resposta.json() == originais[6]


def test_analista_lista_campos_e_valores_exatos(http, originais):
    resposta = http.get("/clientes", headers=_cabecalho("analista"))
    assert resposta.status_code == 200
    dados = resposta.json()
    assert len(dados) == N_REGISTOS
    assert all(set(r) == CAMPOS_ANALISTA for r in dados)
    assert dados == [_esperado_analista(c) for c in originais]


def test_analista_item_campos_e_valores_exatos(http, originais):
    resposta = http.get("/clientes/7", headers=_cabecalho("analista"))
    assert resposta.status_code == 200
    assert resposta.json() == _esperado_analista(originais[6])


def test_analista_nao_recebe_valores_identificativos(http, originais):
    texto = http.get("/clientes", headers=_cabecalho("analista")).text
    for cliente in originais:
        assert cliente["nome"] not in texto
        assert cliente["email"] not in texto
        assert cliente["nif"] not in texto
        assert cliente["morada"] not in texto


def test_publico_recebe_apenas_agregacoes_exatas(http, originais):
    resposta = http.get("/clientes", headers=_cabecalho("publico"))
    assert resposta.status_code == 200
    dados = resposta.json()
    assert set(dados) == AGREGACOES_PUBLICO

    politica = carregar_politicas().obter_politica("clientes", "publico")
    assert dados == agregar_registos(originais, politica)

    for cliente in originais:
        assert cliente["nome"] not in resposta.text
        assert cliente["email"] not in resposta.text
        assert cliente["nif"] not in resposta.text


def test_publico_nao_recebe_registo_individual(http):
    resposta = http.get("/clientes/1", headers=_cabecalho("publico"))
    assert resposta.status_code == 403
    assert resposta.json() == {"erro": "Proibido"}


def test_analista_nao_recebe_campos_novos_do_backend():
    cliente = dict(gerar_clientes(1)[0], telefone="912345678", iban="PT50000201231234567890154")

    async def responder(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/clientes":
            return httpx.Response(200, json=[cliente])
        return httpx.Response(200, json=cliente)

    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.MockTransport(responder),
    )
    http = TestClient(app)

    for caminho in ("/clientes", "/clientes/1"):
        resposta = http.get(caminho, headers=_cabecalho("analista"))
        assert resposta.status_code == 200
        assert "telefone" not in resposta.text and "912345678" not in resposta.text
        assert "iban" not in resposta.text and "PT50" not in resposta.text

    registo = http.get("/clientes/1", headers=_cabecalho("analista")).json()
    assert set(registo) == CAMPOS_ANALISTA
