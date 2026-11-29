"""Testes de entrega da resposta, cabeçalhos e erros genéricos (Fase 3, tarefa 12)."""

import httpx
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from middleware.app import criar_app as criar_middleware_app
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32


def _cliente_com_backend(n_registos: int = 5) -> TestClient:
    backend = criar_backend_app(n=n_registos, chave=CHAVE_BACKEND)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        transport=httpx.ASGITransport(app=backend),
    )
    return TestClient(app, raise_server_exceptions=False)


def test_cabecalhos_seguranca_presentes_em_sucesso_e_erro():
    http = _cliente_com_backend()
    token = gerar_token("administrador", SEGREDO)

    ok = http.get("/clientes", headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200
    assert ok.headers["cache-control"] == "no-store"
    assert ok.headers["x-content-type-options"] == "nosniff"
    assert ok.headers["content-type"] == "application/json; charset=utf-8"

    nao_autorizado = http.get("/clientes")
    assert nao_autorizado.status_code == 401
    assert nao_autorizado.headers["cache-control"] == "no-store"
    assert nao_autorizado.headers["x-content-type-options"] == "nosniff"
    assert nao_autorizado.json() == {"erro": "Não autorizado"}


def test_nao_propaga_cabecalhos_internos_do_backend():
    async def responder_com_cabecalhos_internos(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"id": 1, "nome": "Ana"},
            headers={
                "Server": "uvicorn-interno/1.0",
                "X-Powered-By": "FastAPI-Backend",
                "Via": "1.1 backend-interno",
                "X-Backend-Key": "segredo-interno",
            },
        )

    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        transport=httpx.MockTransport(responder_com_cabecalhos_internos),
    )
    http = TestClient(app)
    token = gerar_token("administrador", SEGREDO)

    resposta = http.get("/clientes/1", headers={"Authorization": f"Bearer {token}"})
    assert resposta.status_code == 200
    for cabecalho in ("server", "x-powered-by", "via", "x-backend-key"):
        assert cabecalho not in resposta.headers


def test_erro_validacao_e_rotas_nao_expoem_detalhes_fastapi():
    http = _cliente_com_backend()
    token = gerar_token("administrador", SEGREDO)
    cabecalhos = {"Authorization": f"Bearer {token}"}

    invalido = http.get("/clientes/abc", headers=cabecalhos)
    assert invalido.status_code == 400
    assert invalido.json() == {"erro": "Pedido inválido"}
    assert "detail" not in invalido.text
    assert "int_parsing" not in invalido.text

    rota_desconhecida = http.get("/desconhecido", headers=cabecalhos)
    assert rota_desconhecida.status_code == 404
    assert rota_desconhecida.json() == {"erro": "Não encontrado"}

    metodo_proibido = http.post("/clientes", headers=cabecalhos)
    assert metodo_proibido.status_code == 405
    assert metodo_proibido.json() == {"erro": "Método não permitido"}


def test_excecao_nao_tratada_devolve_500_generico():
    backend = criar_backend_app(n=5, chave=CHAVE_BACKEND)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        transport=httpx.ASGITransport(app=backend),
    )

    @app.get("/_teste/falha")
    def rota_que_falha():
        raise RuntimeError("detalhe-interno-sensivel-127.0.0.1:8001")

    http = TestClient(app, raise_server_exceptions=False)
    token = gerar_token("administrador", SEGREDO)

    resposta = http.get("/_teste/falha", headers={"Authorization": f"Bearer {token}"})
    assert resposta.status_code == 500
    assert resposta.json() == {"erro": "Erro interno"}
    assert "detalhe-interno-sensivel" not in resposta.text
    assert "8001" not in resposta.text
