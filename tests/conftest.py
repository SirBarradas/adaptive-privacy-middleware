"""Configuração comum dos testes.

Isola os testes das variáveis de ambiente da Fase 4 que possam estar definidas
na shell de quem os corre (ex.: ``RISCO_ATIVO=1`` exportado para uma execução
manual). Os testes que precisam delas definem-nas com ``monkeypatch``.
"""

import pytest

VARIAVEIS_ISOLADAS = ("RISCO_ATIVO", "METRICAS_ENTROPIA")


@pytest.fixture(autouse=True)
def _isolar_variaveis_fase4(monkeypatch):
    for nome in VARIAVEIS_ISOLADAS:
        monkeypatch.delenv(nome, raising=False)
