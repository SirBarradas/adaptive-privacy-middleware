"""Números do Capítulo 4 do relatório da Parte 2 (componente adaptativo).

Aplica as políticas normal e restrita de cada perfil aos dados sintéticos do
backend (100 e 1 000 clientes), com as mesmas funções que o middleware usa, e
imprime S_trans, ∆D, H(X), U, os grupos divulgados ao público, a tabela de
verdade de R(t) e o custo do cálculo de H(X).

Executar a partir da raiz do repositório:
    python report/part2/scripts/medir_componente_adaptativo.py
"""

import itertools
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from backend.dados import gerar_clientes  # noqa: E402
from middleware.entropia import (  # noqa: E402
    entropia_por_atributo,
    entropia_resposta,
    entropia_total,
)
from middleware.metricas import tamanho_json_bytes  # noqa: E402
from middleware.politicas import carregar_politicas  # noqa: E402
from middleware.risco import calcular_risco, risco_elevado  # noqa: E402
from middleware.transformadores import criar_agregador, criar_transformador  # noqa: E402

PERFIS = ("administrador", "analista", "publico")


def main() -> None:
    motor = carregar_politicas()
    transformar = criar_transformador("k" * 64)  # chave de teste: só afeta os pseudónimos
    agregar = criar_agregador()

    print("== Payload, entropia e utilidade por perfil e variante")
    for n in (100, 1000):
        dados = gerar_clientes(n)
        s_orig, h_orig = tamanho_json_bytes(dados), entropia_total(dados)
        print(f"\nn = {n}: S_orig = {s_orig} bytes, H_orig = {h_orig} bits")
        for perfil, restrita in itertools.product(PERFIS, (False, True)):
            politica = motor.obter_politica("clientes", perfil, restrita)
            resposta = motor.aplicar("clientes", perfil, dados, transformar=transformar,
                                     agregar=agregar, restrita=restrita)
            s_trans = tamanho_json_bytes(resposta)
            linha = (f"  {perfil:<13} {'restrita' if restrita else 'normal':<8} "
                     f"S_trans={s_trans:>7}  ∆D={100 * (s_orig - s_trans) / s_orig:6.2f} %  "
                     f"H_trans={entropia_resposta(resposta, politica.modo == 'agregado')}  "
                     f"U={motor.utilidade('clientes', perfil, restrita)}")
            if politica.modo == "agregado":
                linha += "  grupos=" + str({k: len(v) for k, v in resposta.items()})
            print(linha)

    print("\n== H(X) por atributo, n = 100")
    dados = gerar_clientes(100)
    colunas = {"original": entropia_por_atributo(dados)}
    for perfil, restrita in (("administrador", True), ("analista", False), ("analista", True)):
        resposta = motor.aplicar("clientes", perfil, dados, transformar=transformar,
                                 restrita=restrita)
        colunas[f"{perfil}/{'restrita' if restrita else 'normal'}"] = entropia_por_atributo(resposta)
    print("  " + "atributo".ljust(14) + "".join(c.rjust(24) for c in colunas))
    for atributo in colunas["original"]:
        print("  " + atributo.ljust(14)
              + "".join(str(h.get(atributo, "omitido")).rjust(24) for h in colunas.values()))

    print("\n== Tabela de verdade de R(t)")
    config = motor.config_risco
    for origem, horario, finalidade in itertools.product((0, 1), repeat=3):
        risco = calcular_risco(
            "203.0.113.7" if origem else "127.0.0.1",
            datetime(2026, 12, 2, 22 if horario else 10),
            None if finalidade else "analise_estatistica",
            config,
        )
        print(f"  origem={origem} horario={horario} finalidade={finalidade}  "
              f"R(t)={risco}  {'restrita' if risco_elevado(risco, config) else 'normal'}")

    print("\n== Custo de entropia_total (1 aquecimento + 15 execuções; mediana)")
    for n in (100, 1000, 10000):
        dados = gerar_clientes(n)
        entropia_total(dados)
        tempos = []
        for _ in range(15):
            inicio = time.perf_counter()
            entropia_total(dados)
            tempos.append((time.perf_counter() - inicio) * 1000)
        print(f"  n = {n:>5}: {statistics.median(tempos):.1f} ms")


if __name__ == "__main__":
    main()
