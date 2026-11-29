"""Medida de utilidade U de uma política (Fase 4, tarefa 16).

Concretiza a restrição U >= U_min do Capítulo 4 da Parte 1. A utilidade de
uma política em modo ``registos`` é a média dos pesos das ações aplicadas aos
seus campos: um campo mantido vale 1, um campo omitido vale 0 e as
transformações intermédias valem um valor entre os dois.

Em modo ``agregado`` a utilidade não é calculada (limitação documentada em
``docs/fase4-adaptativo.md``).
"""

from collections.abc import Iterable, Mapping

PESOS_POR_DEFEITO: dict[str, float] = {
    "manter": 1.0,
    "generalizar": 0.5,
    "pseudonimizar": 0.5,
    "mascarar": 0.25,
    "omitir": 0.0,
}

# Tolerância para comparações de vírgula flutuante (ex.: 0.1 + 0.2).
TOLERANCIA = 1e-9


def validar_pesos(pesos_raw: object) -> dict[str, float]:
    """Combina pesos configurados com os de defeito; ``ValueError`` se inválidos."""
    if pesos_raw is None:
        return dict(PESOS_POR_DEFEITO)
    if not isinstance(pesos_raw, Mapping):
        raise ValueError("Pesos de utilidade têm de ser um mapa ação -> peso.")

    pesos = dict(PESOS_POR_DEFEITO)
    for acao, peso in pesos_raw.items():
        if acao not in PESOS_POR_DEFEITO:
            raise ValueError(f"Ação desconhecida nos pesos de utilidade: '{acao}'.")
        if isinstance(peso, bool) or not isinstance(peso, (int, float)):
            raise ValueError(f"Peso inválido para '{acao}'.")
        if not 0.0 <= float(peso) <= 1.0:
            raise ValueError(f"Peso de '{acao}' fora de [0, 1].")
        pesos[acao] = float(peso)

    if pesos["manter"] != 1.0 or pesos["omitir"] != 0.0:
        raise ValueError("'manter' tem de valer 1 e 'omitir' tem de valer 0.")
    return pesos


def calcular_utilidade(acoes: Iterable[str], pesos: Mapping[str, float]) -> float:
    """U = média dos pesos das ações; 0 se não houver campos."""
    lista = list(acoes)
    if not lista:
        return 0.0
    return round(sum(pesos[a] for a in lista) / len(lista), 4)


def cumpre_minimo(utilidade: float, u_min: float) -> bool:
    """Verifica U >= U_min com tolerância numérica."""
    return utilidade + TOLERANCIA >= u_min
