"""Aplicação FastAPI do middleware adaptativo de privacidade.

Executar a partir da raiz do repositório:
    python -m middleware.app
"""

import logging
import os
import time
from collections.abc import Iterable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request

from middleware.auth import (
    PERFIS_VALIDOS,
    ErroAutenticacao,
    ErroAutorizacao,
    autenticar_pedido,
)
from middleware.encaminhamento import (
    BACKEND_URL_POR_DEFEITO,
    CABECALHO_CHAVE,
    ErroBackend,
    pedir_ao_backend,
)
from middleware.metricas import ColetorMetricas, tamanho_json_bytes
from middleware.politicas import ErroPolitica, MotorPoliticas, carregar_politicas
from middleware.resposta import (
    JSONUtf8,
    preparar_resposta,
    registar_gestores_erro,
    resposta_erro,
)
from middleware.transformadores import criar_agregador, criar_transformador


def criar_app(
    jwt_secret: str | None = None,
    backend_key: str | None = None,
    backend_url: str | None = None,
    perfis_validos: Iterable[str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    politicas_path: str | Path | None = None,
    motor_politicas: MotorPoliticas | None = None,
    pseudonim_key: str | None = None,
    coletor_metricas: ColetorMetricas | None = None,
) -> FastAPI:
    """Cria a aplicação do middleware.

    Sem argumentos, lê ``JWT_SECRET``, ``BACKEND_KEY`` e ``BACKEND_URL``
    das variáveis de ambiente.
    """
    segredo = jwt_secret if jwt_secret is not None else os.environ.get("JWT_SECRET", "")
    if not segredo:
        # Fail-closed: sem segredo JWT configurado, o middleware não arranca.
        raise RuntimeError("JWT_SECRET não definida (ver .env.example).")

    chave_backend = (
        backend_key if backend_key is not None else os.environ.get("BACKEND_KEY", "")
    )
    if not chave_backend:
        # Fail-closed: sem chave de acesso ao backend, o middleware não arranca.
        raise RuntimeError("BACKEND_KEY não definida (ver .env.example).")

    url_backend = (
        backend_url
        if backend_url is not None
        else os.environ.get("BACKEND_URL", BACKEND_URL_POR_DEFEITO)
    )
    perfis = frozenset(perfis_validos) if perfis_validos is not None else PERFIS_VALIDOS
    motor = (
        motor_politicas
        if motor_politicas is not None
        else carregar_politicas(politicas_path)
    )
    chave_pseudonimo = (
        pseudonim_key
        if pseudonim_key is not None
        else os.environ.get("PSEUDONIM_KEY", "")
    )
    transformador = criar_transformador(chave_pseudonimo)
    agregador = criar_agregador()
    coletor = coletor_metricas if coletor_metricas is not None else ColetorMetricas()

    cliente_backend = httpx.AsyncClient(
        base_url=url_backend,
        headers={CABECALHO_CHAVE: chave_backend},
        timeout=10.0,
        transport=transport,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            await cliente_backend.aclose()

    app = FastAPI(
        title="Adaptive Privacy Middleware",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        default_response_class=JSONUtf8,
        lifespan=lifespan,
    )
    registar_gestores_erro(app)

    @app.middleware("http")
    async def autenticar(request: Request, call_next):
        inicio = time.perf_counter()
        try:
            identidade = autenticar_pedido(
                request.headers.get("Authorization"),
                segredo,
                perfis,
            )
        except ErroAutenticacao:
            coletor.registar(
                perfil="anonimo", recurso="auth", caminho=request.url.path,
                status_code=401,
                latencia_ms=(time.perf_counter() - inicio) * 1000,
                s_orig=0, s_trans=0,
            )
            return resposta_erro(401)
        except ErroAutorizacao:
            coletor.registar(
                perfil="anonimo", recurso="auth", caminho=request.url.path,
                status_code=403,
                latencia_ms=(time.perf_counter() - inicio) * 1000,
                s_orig=0, s_trans=0,
            )
            return resposta_erro(403)

        request.state.identidade = identidade
        return preparar_resposta(await call_next(request))

    async def _encaminhar(recurso: str, caminho: str, perfil: str):
        inicio = time.perf_counter()
        s_orig = 0
        s_trans = 0

        def _registar(status: int) -> None:
            coletor.registar(
                perfil=perfil, recurso=recurso, caminho=caminho,
                status_code=status,
                latencia_ms=(time.perf_counter() - inicio) * 1000,
                s_orig=s_orig, s_trans=s_trans,
            )

        try:
            motor.obter_politica(recurso, perfil)
        except ErroPolitica:
            _registar(403)
            return resposta_erro(403)

        try:
            status_code, dados = await pedir_ao_backend(cliente_backend, caminho)
        except ErroBackend as exc:
            _registar(exc.status_code)
            return resposta_erro(exc.status_code)

        if status_code == 404:
            _registar(404)
            return resposta_erro(404)

        s_orig = tamanho_json_bytes(dados)
        try:
            dados_filtrados = motor.aplicar(
                recurso,
                perfil,
                dados,
                transformar=transformador,
                agregar=agregador,
            )
        except ErroPolitica:
            _registar(403)
            return resposta_erro(403)

        s_trans = tamanho_json_bytes(dados_filtrados)
        _registar(status_code)
        return JSONUtf8(dados_filtrados, status_code=status_code)

    @app.get("/clientes")
    async def listar_clientes(request: Request):
        return await _encaminhar(
            "clientes", "/clientes", request.state.identidade.perfil
        )

    @app.get("/clientes/{cliente_id}")
    async def obter_cliente(cliente_id: int, request: Request):
        return await _encaminhar(
            "clientes", f"/clientes/{cliente_id}", request.state.identidade.perfil
        )

    @app.get("/metricas")
    async def obter_metricas(request: Request):
        if request.state.identidade.perfil != "administrador":
            return resposta_erro(403)
        return JSONUtf8({"resumo": coletor.resumo(), "registos": coletor.listar()})

    return app


if __name__ == "__main__":
    import uvicorn
    from dotenv import load_dotenv

    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    uvicorn.run(
        criar_app(),
        host=os.environ.get("MIDDLEWARE_HOST", "127.0.0.1"),
        port=int(os.environ.get("MIDDLEWARE_PORT", 8000)),
        server_header=False,
    )
