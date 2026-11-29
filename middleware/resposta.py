"""Entrega da resposta HTTP sem revelar detalhes internos (Fase 3, tarefa 12).

Padroniza respostas JSON UTF-8, aplica cabeçalhos de segurança/privacidade
(``Cache-Control: no-store``, ``X-Content-Type-Options: nosniff``), remove
cabeçalhos que identifiquem tecnologia ou backend e uniformiza mensagens de erro.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

TIPO_JSON = "application/json; charset=utf-8"

CABECALHOS_SEGURANCA: dict[str, str] = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
}

CABECALHOS_INTERNOS: tuple[str, ...] = (
    "server",
    "x-powered-by",
    "via",
    "x-backend-key",
)

MENSAGENS_ERRO: dict[int, str] = {
    400: "Pedido inválido",
    401: "Não autorizado",
    403: "Proibido",
    404: "Não encontrado",
    405: "Método não permitido",
    422: "Pedido inválido",
    500: "Erro interno",
    502: "Serviço temporariamente indisponível",
}


class JSONUtf8(JSONResponse):
    """JSON com charset explícito para evitar problemas de encoding no PowerShell."""

    media_type = TIPO_JSON


def preparar_resposta(resposta: Response) -> Response:
    """Aplica cabeçalhos de segurança e remove cabeçalhos internos."""
    for nome in CABECALHOS_INTERNOS:
        if nome in resposta.headers:
            del resposta.headers[nome]
    for nome, valor in CABECALHOS_SEGURANCA.items():
        resposta.headers.setdefault(nome, valor)
    return resposta


def resposta_erro(status_code: int, mensagem: str | None = None) -> JSONUtf8:
    """Constrói resposta de erro genérica sem detalhes internos."""
    texto = mensagem or MENSAGENS_ERRO.get(status_code, "Erro no pedido")
    return preparar_resposta(JSONUtf8({"erro": texto}, status_code=status_code))


def registar_gestores_erro(app: FastAPI) -> None:
    """Uniformiza erros de validação, HTTP e exceções não tratadas."""

    @app.exception_handler(RequestValidationError)
    async def _erro_validacao(_request: Request, _exc: RequestValidationError):
        return resposta_erro(400)

    @app.exception_handler(StarletteHTTPException)
    async def _erro_http(_request: Request, exc: StarletteHTTPException):
        return resposta_erro(exc.status_code)

    @app.exception_handler(Exception)
    async def _erro_interno(_request: Request, _exc: Exception):
        return resposta_erro(500)
