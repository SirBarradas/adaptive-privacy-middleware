"""Testes dos scripts de benchmark (Fase 6, tarefas 18 a 21).

Não medem desempenho: verificam que o gerador de carga e a análise produzem
os números certos, para que as tabelas do relatório sejam de confiança.
Exigem as dependências de benchmarks/requirements-benchmark.txt.
"""

import asyncio
import csv
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("numpy")
pytest.importorskip("pandas")
pytest.importorskip("scipy")
pytest.importorskip("matplotlib")

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "benchmarks"))

import benchmark  # noqa: E402


class _ClienteFalso:
    """Cliente que responde sem rede e regista a concorrência máxima observada."""

    def __init__(self, falhar_em: set[int] | None = None, status: int = 200):
        self.falhar_em = falhar_em or set()
        self.status = status
        self.pedidos = 0
        self.em_curso = 0
        self.max_em_curso = 0

    async def get(self, _url, _headers):
        indice = self.pedidos
        self.pedidos += 1
        self.em_curso += 1
        self.max_em_curso = max(self.max_em_curso, self.em_curso)
        try:
            await asyncio.sleep(0.001)
            if indice in self.falhar_em:
                raise ConnectionError("falha simulada")
            return self.status, b"x" * 10
        finally:
            self.em_curso -= 1


def test_load_envia_exatamente_o_total_pedido():
    cliente = _ClienteFalso()

    resultados = asyncio.run(benchmark.load(cliente, "u", {}, total=37, concurrency=5))

    assert cliente.pedidos == 37
    assert len(resultados) == 37
    assert all(ok and tamanho == 10 for _, ok, tamanho in resultados)


def test_load_nao_excede_a_concorrencia():
    cliente = _ClienteFalso()

    asyncio.run(benchmark.load(cliente, "u", {}, total=50, concurrency=4))

    assert cliente.max_em_curso == 4


def test_load_regista_excecoes_como_falhas_sem_interromper():
    cliente = _ClienteFalso(falhar_em={0, 5})

    resultados = asyncio.run(benchmark.load(cliente, "u", {}, total=10, concurrency=2))

    assert len(resultados) == 10
    assert sum(1 for _, ok, _ in resultados if not ok) == 2


def test_load_conta_respostas_nao_2xx_como_falhas():
    cliente = _ClienteFalso(status=403)

    resultados = asyncio.run(benchmark.load(cliente, "u", {}, total=3, concurrency=1))

    assert [ok for _, ok, _ in resultados] == [False, False, False]


def test_write_cria_csv_com_cabecalho(tmp_path):
    destino = tmp_path / "t.csv"

    benchmark.write(destino, [{"a": 1, "b": 2}, {"a": 3, "b": 4}])

    with open(destino, encoding="utf-8") as f:
        assert list(csv.DictReader(f)) == [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]


def _escrever_resultados_sinteticos(pasta: Path) -> None:
    """Duas repetições; o middleware é sempre 5 ms (rep 1) e 7 ms (rep 2) mais lento."""
    runs = []
    for rep, extra in ((1, 5.0), (2, 7.0)):
        for caminho, base in (("direct", 10.0), ("middleware", 10.0 + extra)):
            runs.append({
                "rep": rep, "path": caminho, "profile": "analista", "n": 10,
                "concurrency": 1, "mean_ms": base, "p50_ms": base, "p95_ms": base,
                "rps": 100.0, "errors": 0,
                "cpu_pct": 50.0 if caminho == "middleware" else "",
                "rss_mean_mb": 80.0 if caminho == "middleware" else "",
                "rss_peak_mb": 90.0 if caminho == "middleware" else "",
            })
    benchmark.write(pasta / "runs.csv", runs)
    benchmark.write(pasta / "payload.csv", [{
        "profile": "analista", "n": 10, "S_orig": 1000, "S_trans": 780,
        "delta_D": 220, "reduction_pct": 22.0, "H_orig": 40.0, "H_trans": 30.0,
    }])


def test_analyze_calcula_sobrecarga_emparelhada(tmp_path):
    pd = pytest.importorskip("pandas")
    _escrever_resultados_sinteticos(tmp_path)

    proc = subprocess.run(
        [sys.executable, str(RAIZ / "benchmarks" / "analyze.py"), "--dir", str(tmp_path)],
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr

    over = pd.read_csv(tmp_path / "table_overhead.csv")
    media = over[over["metric"] == "mean_ms"].iloc[0]
    assert media["overhead_ms"] == pytest.approx(6.0)
    assert media["overhead_pct"] == pytest.approx(60.0)
    assert media["ci95_low"] < 6.0 < media["ci95_high"]
    for nome in ("table_summary.csv", "tables.md", "fig_latency.png",
                 "fig_payload.png", "fig_entropy.png"):
        assert (tmp_path / nome).exists(), nome


def test_resultados_publicados_sao_coerentes():
    """Os CSV em benchmarks/results/ cobrem todas as condições de config.json."""
    pd = pytest.importorskip("pandas")
    import json

    pasta = RAIZ / "benchmarks" / "results"
    cfg = json.loads((RAIZ / "benchmarks" / "config.json").read_text(encoding="utf-8"))
    runs = pd.read_csv(pasta / "runs.csv")
    payload = pd.read_csv(pasta / "payload.csv")

    esperadas = len(cfg["profiles"]) * len(cfg["records"]) * len(cfg["concurrency"]) * 2
    assert len(runs) == esperadas * cfg["repetitions"]
    assert set(runs["path"]) == {"direct", "middleware"}
    assert (payload["S_trans"] <= payload["S_orig"]).all()
    assert (payload["H_trans"] <= payload["H_orig"]).all()
    admin = payload[payload["profile"] == "administrador"]
    assert (admin["delta_D"] == 0).all()
