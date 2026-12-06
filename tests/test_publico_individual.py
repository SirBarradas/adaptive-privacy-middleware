"""O perfil público (só agregados) não recebe registos individuais (Fase 7, tarefa 22).

A recusa acontece antes do encaminhamento e é igual para ids existentes e
inexistentes, para não revelar que clientes existem (oráculo 403/404).
"""

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from middleware.app import criar_app as criar_middleware_app
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32
N_REGISTOS = 20


class _TransporteComContador(httpx.ASGITransport):
    """ASGITransport que guarda os caminhos que chegaram realmente ao backend."""

    def __init__(self, app):
        super().__init__(app=app)
        self.caminhos: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.caminhos.append(request.url.path)
        return await super().handle_async_request(request)


def _cliente() -> tuple[TestClient, _TransporteComContador]:
    backend = criar_backend_app(n=N_REGISTOS, chave=CHAVE_BACKEND)
    transporte = _TransporteComContador(backend)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=transporte,
    )
    return TestClient(app), transporte


def _cabecalho(perfil: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {gerar_token(perfil, SEGREDO)}"}


@pytest.mark.parametrize("cliente_id", [1, N_REGISTOS, N_REGISTOS + 1, 99999])
def test_publico_registo_individual_recusado_sem_contactar_backend(cliente_id):
    http, transporte = _cliente()

    resposta = http.get(f"/clientes/{cliente_id}", headers=_cabecalho("publico"))

    assert resposta.status_code == 403
    assert resposta.json() == {"erro": "Proibido"}
    assert transporte.caminhos == []


def test_publico_nao_consegue_enumerar_ids_existentes():
    """Um id existente e um inexistente têm de ter exatamente a mesma resposta."""
    http, _ = _cliente()
    cabecalho = _cabecalho("publico")

    existente = http.get("/clientes/1", headers=cabecalho)
    inexistente = http.get(f"/clientes/{N_REGISTOS + 1}", headers=cabecalho)

    assert existente.status_code == inexistente.status_code
    assert existente.content == inexistente.content


@pytest.mark.parametrize("perfil", ["administrador", "analista"])
def test_perfis_com_registos_continuam_a_receber_200_e_404(perfil):
    """Regressão: a correção do público não pode afetar os outros perfis."""
    http, transporte = _cliente()
    cabecalho = _cabecalho(perfil)

    assert http.get("/clientes/1", headers=cabecalho).status_code == 200
    assert http.get(f"/clientes/{N_REGISTOS + 1}", headers=cabecalho).status_code == 404
    assert transporte.caminhos == ["/clientes/1", f"/clientes/{N_REGISTOS + 1}"]


def test_publico_continua_a_receber_agregados_na_lista():
    http, _ = _cliente()

    resposta = http.get("/clientes", headers=_cabecalho("publico"))

    assert resposta.status_code == 200
    assert isinstance(resposta.json(), dict)
