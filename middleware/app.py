"""Aplicação FastAPI do middleware adaptativo de privacidade.

Executar a partir da raiz do repositório:
    python -m middleware.app
"""

import logging
import os
import re
import time
from collections.abc import Callable, Iterable
from contextlib import asynccontextmanager
from datetime import datetime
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
from middleware.entropia import entropia_resposta, entropia_total
from middleware.metricas import ColetorMetricas, tamanho_json_bytes
from middleware.politicas import ErroPolitica, MotorPoliticas, carregar_politicas
from middleware.resposta import (
    JSONUtf8,
    preparar_resposta,
    registar_gestores_erro,
    resposta_erro,
)
from middleware.risco import CABECALHO_FINALIDADE, calcular_risco, risco_elevado
from middleware.transformadores import criar_agregador, criar_transformador

VALORES_VERDADEIROS = frozenset({"1", "true", "sim", "yes", "on"})

# Segmentos numéricos do caminho (ids de clientes) que não vão para as métricas.
_SEGMENTO_ID = re.compile(r"/\d+(?=/|$)")


def caminho_para_metricas(caminho: str) -> str:
    """Substitui ids no caminho por ``{id}``, para as métricas não guardarem
    identificadores de clientes (ex.: ``/clientes/7`` -> ``/clientes/{id}``)."""
    return _SEGMENTO_ID.sub("/{id}", caminho)


def _env_bool(nome: str, por_defeito: bool) -> bool:
    valor = os.environ.get(nome)
    if valor is None or not valor.strip():
        return por_defeito
    return valor.strip().lower() in VALORES_VERDADEIROS


# Tamanho mínimo dos segredos (HS256 e chave partilhada): 32 caracteres, o que
# um token_hex(16) produz. Também apanha marcadores por substituir ("<gerar>").
TAMANHO_MINIMO_SEGREDO = 32


def _exigir_segredo(nome: str, valor: str) -> None:
    """Fail-closed: o middleware não arranca sem segredo ou com um segredo fraco."""
    if not valor:
        raise RuntimeError(f"{nome} não definida (ver .env.example).")
    if len(valor) < TAMANHO_MINIMO_SEGREDO:
        raise RuntimeError(
            f"{nome} com menos de {TAMANHO_MINIMO_SEGREDO} caracteres (ver .env.example)."
        )


def _relogio_local() -> datetime:
    """Hora local do servidor (usada pelo fator horário de R(t))."""
    return datetime.now().astimezone()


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
    risco_ativo: bool | None = None,
    relogio: Callable[[], datetime] | None = None,
    calcular_entropia: bool | None = None,
) -> FastAPI:
    """Cria a aplicação do middleware.

    Sem argumentos, lê ``JWT_SECRET``, ``BACKEND_KEY`` e ``BACKEND_URL``
    das variáveis de ambiente, e ainda ``RISCO_ATIVO`` (componente adaptativo,
    desligado por defeito) e ``METRICAS_ENTROPIA`` (ligado por defeito).
    """
    segredo = jwt_secret if jwt_secret is not None else os.environ.get("JWT_SECRET", "")
    _exigir_segredo("JWT_SECRET", segredo)

    chave_backend = (
        backend_key if backend_key is not None else os.environ.get("BACKEND_KEY", "")
    )
    _exigir_segredo("BACKEND_KEY", chave_backend)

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
    if chave_pseudonimo:
        # Opcional (sem ela o analista recebe 403), mas, se existir, não pode ser
        # fraca: com ids sequenciais, uma chave conhecida reverte os pseudónimos.
        _exigir_segredo("PSEUDONIM_KEY", chave_pseudonimo)
    transformador = criar_transformador(chave_pseudonimo)
    agregador = criar_agregador()
    coletor = coletor_metricas if coletor_metricas is not None else ColetorMetricas()

    adaptativo = (
        risco_ativo if risco_ativo is not None else _env_bool("RISCO_ATIVO", False)
    )
    config_risco = motor.config_risco
    if adaptativo and config_risco is None:
        # Fail-closed: pediu-se adaptação ao risco mas a política não a define.
        raise RuntimeError("RISCO_ATIVO ligado mas 'politicas.yaml' não tem secção 'risco'.")
    obter_instante = relogio if relogio is not None else _relogio_local
    com_entropia = (
        calcular_entropia
        if calcular_entropia is not None
        else _env_bool("METRICAS_ENTROPIA", True)
    )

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
                perfil="anonimo", recurso="auth",
                caminho=caminho_para_metricas(request.url.path),
                status_code=401,
                latencia_ms=(time.perf_counter() - inicio) * 1000,
                s_orig=0, s_trans=0,
            )
            return resposta_erro(401)
        except ErroAutorizacao:
            coletor.registar(
                perfil="anonimo", recurso="auth",
                caminho=caminho_para_metricas(request.url.path),
                status_code=403,
                latencia_ms=(time.perf_counter() - inicio) * 1000,
                s_orig=0, s_trans=0,
            )
            return resposta_erro(403)

        request.state.identidade = identidade
        return preparar_resposta(await call_next(request))

    async def _encaminhar(
        recurso: str, caminho: str, request: Request, individual: bool = False
    ):
        inicio = time.perf_counter()
        perfil = request.state.identidade.perfil
        s_orig = 0
        s_trans = 0
        utilidade = None
        h_orig = None
        h_trans = None

        # Fase 4: R(t) decide se se aplica a variante restrita da política.
        risco = None
        restrita = False
        if adaptativo:
            origem = request.client.host if request.client else None
            risco = calcular_risco(
                origem,
                obter_instante(),
                request.headers.get(CABECALHO_FINALIDADE),
                config_risco,
            )
            restrita = risco_elevado(risco, config_risco)
        variante = "restrita" if restrita else "normal"

        def _registar(status: int) -> None:
            coletor.registar(
                perfil=perfil, recurso=recurso,
                caminho=caminho_para_metricas(caminho),
                status_code=status,
                latencia_ms=(time.perf_counter() - inicio) * 1000,
                s_orig=s_orig, s_trans=s_trans,
                risco=risco, variante=variante, utilidade=utilidade,
                h_orig=h_orig, h_trans=h_trans,
            )

        try:
            politica = motor.obter_politica(recurso, perfil, restrita)
            utilidade = motor.utilidade(recurso, perfil, restrita)
        except ErroPolitica:
            _registar(403)
            return resposta_erro(403)

        if individual and politica.modo == "agregado":
            # Um perfil só com agregados nunca recebe registos individuais: recusa
            # antes de contactar o backend, o que também evita revelar, pela
            # diferença entre 403 e 404, que ids existem.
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
                restrita=restrita,
            )
        except ErroPolitica:
            _registar(403)
            return resposta_erro(403)

        s_trans = tamanho_json_bytes(dados_filtrados)
        if com_entropia:
            h_orig = entropia_total(dados)
            h_trans = entropia_resposta(dados_filtrados, politica.modo == "agregado")
        _registar(status_code)
        return JSONUtf8(dados_filtrados, status_code=status_code)

    @app.get("/clientes")
    async def listar_clientes(request: Request):
        return await _encaminhar("clientes", "/clientes", request)

    @app.get("/clientes/{cliente_id}")
    async def obter_cliente(cliente_id: int, request: Request):
        return await _encaminhar(
            "clientes", f"/clientes/{cliente_id}", request, individual=True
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
        # O access log do uvicorn regista o IP do cliente (dado pessoal no RGPD);
        # as métricas próprias (middleware.metricas) já registam o necessário sem PII.
        access_log=False,
    )
