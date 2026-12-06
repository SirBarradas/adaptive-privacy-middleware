"""As métricas não guardam identificadores de clientes (Fase 7, tarefa 22).

O campo ``caminho`` regista o padrão da rota (``/clientes/{id}``) em vez do
pedido concreto (``/clientes/7``), também nos pedidos recusados na autenticação.
"""

import re

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from middleware.app import caminho_para_metricas, criar_app as criar_middleware_app
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32
ID_NO_CAMINHO = re.compile(r"/\d+(/|$)")


def _cliente() -> TestClient:
    backend = criar_backend_app(n=20, chave=CHAVE_BACKEND)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.ASGITransport(app=backend),
    )
    return TestClient(app)


def _cabecalho(perfil: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {gerar_token(perfil, SEGREDO)}"}


def _registos(http: TestClient) -> list[dict]:
    return http.get("/metricas", headers=_cabecalho("administrador")).json()["registos"]


@pytest.mark.parametrize("perfil", ["administrador", "analista", "publico"])
def test_metricas_nao_registam_id_do_cliente_no_caminho(perfil):
    http = _cliente()
    http.get("/clientes/7", headers=_cabecalho(perfil))
    http.get("/clientes/13", headers=_cabecalho(perfil))

    caminhos = [r["caminho"] for r in _registos(http) if r["recurso"] == "clientes"]

    assert caminhos == ["/clientes/{id}", "/clientes/{id}"]


def test_metricas_de_pedido_nao_autenticado_nao_registam_id():
    http = _cliente()
    http.get("/clientes/7")

    caminhos = [r["caminho"] for r in _registos(http) if r["status_code"] == 401]

    assert caminhos
    assert not any(ID_NO_CAMINHO.search(c) for c in caminhos)


@pytest.mark.parametrize(
    ("caminho", "esperado"),
    [
        ("/clientes", "/clientes"),
        ("/clientes/7", "/clientes/{id}"),
        ("/clientes/12345/", "/clientes/{id}/"),
        ("/clientes/abc", "/clientes/abc"),
        ("/metricas", "/metricas"),
    ],
)
def test_caminho_para_metricas(caminho, esperado):
    assert caminho_para_metricas(caminho) == esperado
