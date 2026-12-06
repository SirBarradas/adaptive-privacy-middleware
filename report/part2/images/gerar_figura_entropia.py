"""Gera fig_entropia_atributos.png (Capítulo 4 do relatório da Parte 2).

H(X) de cada atributo, com 100 clientes sintéticos: resposta do backend e
resposta entregue ao analista nas variantes normal e restrita. Os valores vêm
do próprio código do middleware, por isso a figura acompanha a política.

Executar a partir da raiz do repositório (requer matplotlib):
    python report/part2/images/gerar_figura_entropia.py
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parents[2]))

from backend.dados import gerar_clientes  # noqa: E402
from middleware.entropia import entropia_por_atributo  # noqa: E402
from middleware.politicas import carregar_politicas  # noqa: E402
from middleware.transformadores import criar_agregador, criar_transformador  # noqa: E402

N = 100
# Paleta categórica de referência (3 primeiras posições: seguras para daltonismo).
SERIES = [
    ("Backend (original)", "#257de0", None),
    ("Analista, variante normal", "#f47230", False),
    ("Analista, variante restrita", "#00b894", True),
]
TEXTO, TEXTO_SEC, GRELHA = "#191919", "#666666", "#e6e6e6"


def main() -> None:
    dados = gerar_clientes(N)
    motor = carregar_politicas()
    transformar = criar_transformador("k" * 64)
    agregar = criar_agregador()

    valores = []
    for _, _, restrita in SERIES:
        if restrita is None:
            valores.append(entropia_por_atributo(dados))
        else:
            resposta = motor.aplicar(
                "clientes", "analista", dados,
                transformar=transformar, agregar=agregar, restrita=restrita,
            )
            valores.append(entropia_por_atributo(resposta))
    atributos = list(valores[0])

    altura_barra, intervalo = 0.26, 0.02
    fig, ax = plt.subplots(figsize=(6.3, 5.0))
    for i, ((rotulo, cor, _), h) in enumerate(zip(SERIES, valores)):
        for j, atributo in enumerate(atributos):
            y = j + (i - 1) * (altura_barra + intervalo)
            if atributo in h:
                ax.barh(y, h[atributo], height=altura_barra, color=cor,
                        label=rotulo if j == 0 else None)
            else:
                ax.text(0.08, y, "omitido", va="center", ha="left",
                        fontsize=6.5, color=TEXTO_SEC, style="italic")

    ax.set_yticks(range(len(atributos)), atributos)
    ax.invert_yaxis()
    ax.set_xlabel("H(X) do atributo (bits)", color=TEXTO, fontsize=9)
    ax.set_xlim(0, 7.2)
    ax.tick_params(colors=TEXTO_SEC, labelsize=8, length=0)
    for lado in ("top", "right", "left"):
        ax.spines[lado].set_visible(False)
    ax.spines["bottom"].set_color(GRELHA)
    ax.xaxis.grid(True, color=GRELHA, linewidth=0.6)
    ax.set_axisbelow(True)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=False,
              fontsize=7.5, handlelength=1.2, columnspacing=1.2, labelcolor=TEXTO)
    fig.tight_layout()
    fig.savefig(AQUI / "fig_entropia_atributos.png", dpi=300)
    print("Figura em", AQUI / "fig_entropia_atributos.png")


if __name__ == "__main__":
    main()
