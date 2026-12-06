"""Testes de encaminhamento para o backend (Fase 3, tarefa 9)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from middleware.app import criar_app as criar_middleware_app
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32


class _TransporteComContador(httpx.ASGITransport):
    """ASGITransport que conta quantos pedidos chegaram realmente ao backend."""

    def __init__(self, app):
        super().__init__(app=app)
        self.pedidos = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.pedidos += 1
        return await super().handle_async_request(request)


def _cliente_integrado(
    n_registos: int = 10,
    chave_middleware: str = CHAVE_BACKEND,
    chave_backend: str = CHAVE_BACKEND,
) -> tuple[TestClient, _TransporteComContador]:
    backend = criar_backend_app(n=n_registos, chave=chave_backend)
    transporte = _TransporteComContador(backend)
    middleware = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=chave_middleware,
        transport=transporte,
    )
    return TestClient(middleware), transporte


def test_encaminha_listar_clientes_para_backend():
    http, transporte = _cliente_integrado(n_registos=10)
    token = gerar_token("administrador", SEGREDO)

    resposta = http.get("/clientes", headers={"Authorization": f"Bearer {token}"})
    assert resposta.status_code == 200
    assert resposta.headers["content-type"] == "application/json; charset=utf-8"
    dados = resposta.json()
    assert len(dados) == 10
    assert dados[0]["id"] == 1
    assert transporte.pedidos == 1


def test_encaminha_obter_cliente_e_propaga_404():
    http, transporte = _cliente_integrado(n_registos=10)
    token = gerar_token("administrador", SEGREDO)
    cabecalhos = {"Authorization": f"Bearer {token}"}

    ok = http.get("/clientes/3", headers=cabecalhos)
    assert ok.status_code == 200
    assert ok.json()["id"] == 3

    nao_encontrado = http.get("/clientes/999", headers=cabecalhos)
    assert nao_encontrado.status_code == 404
    assert nao_encontrado.json() == {"erro": "Não encontrado"}
    assert transporte.pedidos == 2


@pytest.mark.parametrize(
    "cabecalhos, codigo_esperado",
    [
        pytest.param({}, 401, id="sem_token"),
        pytest.param({"Authorization": "Bearer invalido"}, 401, id="token_invalido"),
    ],
)
def test_nao_contacta_backend_quando_autenticacao_falha(cabecalhos, codigo_esperado):
    http, transporte = _cliente_integrado(n_registos=10)

    resposta = http.get("/clientes", headers=cabecalhos)
    assert resposta.status_code == codigo_esperado
    assert transporte.pedidos == 0


def test_backend_indisponivel_devolve_502_sem_detalhes_internos():
    async def falhar_ligacao(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Ligação recusada a 127.0.0.1:8001")

    middleware = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        transport=httpx.MockTransport(falhar_ligacao),
    )
    http = TestClient(middleware)
    token = gerar_token("administrador", SEGREDO)

    resposta = http.get("/clientes", headers={"Authorization": f"Bearer {token}"})
    assert resposta.status_code == 502
    assert resposta.json() == {"erro": "Serviço temporariamente indisponível"}
    assert "8001" not in resposta.text


def test_chave_backend_errada_devolve_502_sem_expor_401_interno():
    http, transporte = _cliente_integrado(
        n_registos=10,
        chave_middleware="chave-errada-" + "x" * 32,
        chave_backend=CHAVE_BACKEND,
    )
    token = gerar_token("administrador", SEGREDO)

    resposta = http.get("/clientes", headers={"Authorization": f"Bearer {token}"})
    assert resposta.status_code == 502
    assert resposta.json() == {"erro": "Serviço temporariamente indisponível"}
    assert transporte.pedidos == 1


def test_nao_arranca_sem_backend_key(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", SEGREDO)
    monkeypatch.delenv("BACKEND_KEY", raising=False)
    with pytest.raises(RuntimeError):
        criar_middleware_app()
