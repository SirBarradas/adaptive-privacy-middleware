"""Autenticação JWT e identificação do perfil (Fase 3, tarefa 8).

O perfil é extraído exclusivamente do token JWT assinado (cabeçalho
``Authorization: Bearer <token>``), nunca de parâmetros ou cabeçalhos do pedido.
"""

from collections.abc import Iterable
from dataclasses import dataclass

import jwt

ISSUER = "apm-idp-teste"
AUDIENCE = "adaptive-privacy-middleware"
ALGORITMO = "HS256"
PERFIS_VALIDOS = frozenset({"administrador", "analista", "publico"})


class ErroAutenticacao(Exception):
    """Token ausente, mal formado, expirado ou com assinatura/claims inválidos (401)."""


class ErroAutorizacao(Exception):
    """Token válido, mas sem perfil ou com perfil desconhecido (403)."""


@dataclass(frozen=True, slots=True)
class Identidade:
    """Identidade autenticada extraída do token JWT."""

    sub: str
    perfil: str


def extrair_token_bearer(cabecalho: str | None) -> str:
    """Extrai o token do cabeçalho ``Authorization: Bearer <token>``."""
    if not cabecalho:
        raise ErroAutenticacao("Cabeçalho Authorization ausente.")

    partes = cabecalho.strip().split()
    if len(partes) != 2 or partes[0].lower() != "bearer" or not partes[1]:
        raise ErroAutenticacao("Cabeçalho Authorization inválido.")

    return partes[1]


def validar_token(token: str, segredo: str, perfis_validos: Iterable[str] = PERFIS_VALIDOS, ) -> Identidade:
    """Valida assinatura, algoritmo, validade e claims de um JWT HS256."""
    if not segredo:
        raise ValueError("JWT_SECRET não pode ser vazio.")

    try:
        payload = jwt.decode(
            token,
            segredo,
            algorithms=[ALGORITMO],
            issuer=ISSUER,
            audience=AUDIENCE,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise ErroAutenticacao("Token inválido.") from exc

    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        raise ErroAutenticacao("Claim sub inválido.")

    perfil = payload.get("perfil")
    if not isinstance(perfil, str) or perfil not in set(perfis_validos):
        raise ErroAutorizacao("Perfil ausente ou desconhecido.")

    return Identidade(sub=sub, perfil=perfil)


def autenticar_pedido(
    cabecalho_authorization: str | None,
    segredo: str,
    perfis_validos: Iterable[str] = PERFIS_VALIDOS,
) -> Identidade:
    """Extrai e valida o token Bearer de um pedido HTTP."""
    token = extrair_token_bearer(cabecalho_authorization)
    return validar_token(token, segredo, perfis_validos)
