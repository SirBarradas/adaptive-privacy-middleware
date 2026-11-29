"""Encaminhamento de pedidos autorizados para o backend (Fase 3, tarefa 9).

Reenvia o pedido ao backend com a chave partilhada (``X-Backend-Key``) e
devolve a resposta completa para ser processada pelo motor de políticas.
"""

from typing import Any

import httpx

CABECALHO_CHAVE = "X-Backend-Key"
BACKEND_URL_POR_DEFEITO = "http://127.0.0.1:8001"


class ErroBackend(Exception):
    """Falha ao comunicar com o backend ou resposta inesperada (502)."""

    def __init__(self, mensagem: str, status_code: int = 502) -> None:
        super().__init__(mensagem)
        self.status_code = status_code


async def pedir_ao_backend(
    cliente_http: httpx.AsyncClient,
    caminho: str,
) -> tuple[int, Any]:
    """Faz um pedido GET ao backend e devolve ``(status_code, dados_json)``.

    Propaga ``404`` quando o recurso não existe no backend. Falhas de rede,
    timeouts ou respostas inesperadas (incluindo 401/5xx do backend) geram
    ``ErroBackend`` com código ``502`` para não expor detalhes internos.
    """
    try:
        resposta = await cliente_http.get(caminho)
    except httpx.RequestError as exc:
        raise ErroBackend("Backend indisponível.") from exc

    if resposta.status_code == 404:
        return 404, {"erro": "Não encontrado"}

    if resposta.status_code >= 400:
        raise ErroBackend("Erro na resposta do backend.")

    try:
        dados = resposta.json()
    except ValueError as exc:
        raise ErroBackend("Resposta inválida do backend.") from exc

    return resposta.status_code, dados
