"""Entropia de Shannon dos atributos expostos (Fase 4, tarefa 14).

Implementa a equação H(X) = -Σ P(x_i) log2 P(x_i) do Capítulo 4 da Parte 1,
calculada por atributo sobre uma lista de registos, antes (resposta do backend)
e depois (resposta entregue ao cliente) da transformação.

Convenções:
- valores ``None`` são ignorados;
- a entropia total de uma resposta é a soma das entropias por atributo
  (limite superior: ignora correlações entre atributos);
- um único registo não tem distribuição (H seria sempre 0), por isso
  ``entropia_total`` devolve ``None`` nesse caso;
- uma saída agregada não expõe atributos individuais: H = 0.
"""

from collections import Counter
from collections.abc import Iterable
import json
import math
from typing import Any


def _normalizar(valor: Any) -> Any:
    """Torna o valor hashable (listas/objetos JSON passam a texto canónico)."""
    if isinstance(valor, (dict, list)):
        return json.dumps(valor, sort_keys=True, ensure_ascii=False)
    return valor


def entropia(valores: Iterable[Any]) -> float:
    """Entropia de Shannon (bits) da distribuição empírica de ``valores``."""
    contagens = Counter(_normalizar(v) for v in valores if v is not None)
    n = sum(contagens.values())
    if n == 0:
        return 0.0
    h = -sum((c / n) * math.log2(c / n) for c in contagens.values())
    return round(h, 4) + 0.0  # + 0.0 evita "-0.0"


def entropia_por_atributo(registos: list[dict[str, Any]]) -> dict[str, float]:
    """Entropia de cada atributo presente nos registos (ordem de aparição)."""
    atributos: dict[str, None] = {}
    for registo in registos:
        if isinstance(registo, dict):
            atributos.update(dict.fromkeys(registo))
    return {
        atributo: entropia(
            r.get(atributo) for r in registos if isinstance(r, dict)
        )
        for atributo in atributos
    }


def entropia_total(dados: Any) -> float | None:
    """Soma das entropias por atributo de uma lista de registos.

    Devolve ``None`` quando ``dados`` não é uma lista (ex.: um único registo).
    """
    if not isinstance(dados, list):
        return None
    return round(sum(entropia_por_atributo(dados).values()), 4)


def entropia_resposta(dados_transformados: Any, agregado: bool) -> float | None:
    """Entropia da resposta entregue: 0 em modo agregado, senão ``entropia_total``."""
    if agregado:
        return 0.0
    return entropia_total(dados_transformados)
