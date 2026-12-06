"""Gestão de chaves (Fase 7, tarefa 23; ameaças da secção 5.4).

O .env.example não publica segredos concretos e middleware e backend recusam
arrancar com segredos ausentes, curtos ou com os marcadores por substituir.
"""

import re
from pathlib import Path

import pytest

from backend.app import criar_app as criar_backend_app
from middleware.app import TAMANHO_MINIMO_SEGREDO, criar_app as criar_middleware_app

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
RAIZ = Path(__file__).resolve().parent.parent


def _valores_env_exemplo() -> dict[str, str]:
    valores = {}
    for linha in (RAIZ / ".env.example").read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            nome, valor = linha.split("=", 1)
            valores[nome.strip()] = valor.strip()
    return valores


@pytest.mark.parametrize("nome", ["JWT_SECRET", "PSEUDONIM_KEY", "BACKEND_KEY"])
def test_env_example_nao_publica_segredos_reais(nome):
    """Quem copiar o .env.example sem o alterar não pode ficar com chaves conhecidas."""
    valores = _valores_env_exemplo()

    assert nome in valores
    assert not re.fullmatch(r"[0-9a-fA-F]{32,}", valores[nome]), (
        f"{nome} no .env.example tem um segredo concreto; usar um marcador."
    )


@pytest.mark.parametrize("nome", ["JWT_SECRET", "BACKEND_KEY"])
def test_marcadores_do_env_example_sao_recusados_no_arranque(nome):
    """Se alguém copiar o .env.example sem substituir os valores, o middleware não arranca."""
    marcador = _valores_env_exemplo()[nome]
    argumento = {"JWT_SECRET": "jwt_secret", "BACKEND_KEY": "backend_key"}[nome]
    base = {"jwt_secret": SEGREDO, "backend_key": CHAVE_BACKEND}

    with pytest.raises(RuntimeError, match=nome):
        criar_middleware_app(**{**base, argumento: marcador})


@pytest.mark.parametrize("argumento", ["jwt_secret", "backend_key"])
def test_middleware_recusa_arrancar_com_segredos_curtos(argumento):
    base = {"jwt_secret": SEGREDO, "backend_key": CHAVE_BACKEND}
    curto = "x" * (TAMANHO_MINIMO_SEGREDO - 1)

    with pytest.raises(RuntimeError):
        criar_middleware_app(**{**base, argumento: curto})


@pytest.mark.parametrize("argumento", ["jwt_secret", "backend_key"])
def test_middleware_aceita_segredos_com_o_tamanho_minimo(argumento):
    base = {"jwt_secret": SEGREDO, "backend_key": CHAVE_BACKEND}
    minimo = "x" * TAMANHO_MINIMO_SEGREDO

    criar_middleware_app(**{**base, argumento: minimo})


def test_marcador_da_pseudonim_key_e_recusado_no_arranque():
    """Com a PSEUDONIM_KEY por substituir, os pseudónimos seriam revertíveis por qualquer um."""
    marcador = _valores_env_exemplo()["PSEUDONIM_KEY"]

    with pytest.raises(RuntimeError, match="PSEUDONIM_KEY"):
        criar_middleware_app(
            jwt_secret=SEGREDO, backend_key=CHAVE_BACKEND, pseudonim_key=marcador
        )


def test_pseudonim_key_curta_e_recusada_mas_ausente_e_permitida():
    """Ausente: o analista recebe 403 (fail-closed no pedido). Curta: não arranca."""
    base = {"jwt_secret": SEGREDO, "backend_key": CHAVE_BACKEND}

    criar_middleware_app(**base, pseudonim_key="")
    with pytest.raises(RuntimeError, match="PSEUDONIM_KEY"):
        criar_middleware_app(**base, pseudonim_key="x" * (TAMANHO_MINIMO_SEGREDO - 1))


def test_backend_recusa_arrancar_com_o_marcador_do_env_example():
    """Sem esta verificação, X-Backend-Key: <gerar> daria acesso direto ao backend."""
    with pytest.raises(RuntimeError, match="BACKEND_KEY"):
        criar_backend_app(n=10, chave=_valores_env_exemplo()["BACKEND_KEY"])


def test_backend_recusa_chave_curta_e_aceita_o_tamanho_minimo():
    with pytest.raises(RuntimeError, match="BACKEND_KEY"):
        criar_backend_app(n=10, chave="x" * (TAMANHO_MINIMO_SEGREDO - 1))

    criar_backend_app(n=10, chave="x" * TAMANHO_MINIMO_SEGREDO)
