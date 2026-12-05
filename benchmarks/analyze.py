"""Tabelas e gráficos a partir de runs.csv e payload.csv."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

ap = argparse.ArgumentParser()
ap.add_argument("--dir", default=str(Path(__file__).resolve().parent / "results"))
d = Path(ap.parse_args().dir)
runs, pay = pd.read_csv(d / "runs.csv"), pd.read_csv(d / "payload.csv")
keys = ["profile", "n", "concurrency"]

# Resumo por condição: média entre repetições
summary = runs.groupby(keys + ["path"])[["mean_ms", "p50_ms", "p95_ms", "rps", "errors",
                                         "cpu_pct", "rss_mean_mb", "rss_peak_mb"]].mean().reset_index()
summary.to_csv(d / "table_summary.csv", index=False)

# Sobrecarga emparelhada por repetição, com IC95% (t de Student)
rows = []
for metric in ["mean_ms", "p50_ms", "p95_ms"]:
    wide = runs.pivot_table(index=keys + ["rep"], columns="path", values=metric)
    for key, g in wide.groupby(level=keys):
        diff = (g["middleware"] - g["direct"]).to_numpy()
        half = stats.t.ppf(0.975, len(diff) - 1) * stats.sem(diff) if len(diff) > 1 else np.nan
        rows.append({**dict(zip(keys, key)), "metric": metric, "reps": len(diff),
                     "direct_ms": g["direct"].mean(), "middleware_ms": g["middleware"].mean(),
                     "overhead_ms": diff.mean(), "ci95_low": diff.mean() - half,
                     "ci95_high": diff.mean() + half,
                     "overhead_pct": 100 * diff.mean() / g["direct"].mean()})
over = pd.DataFrame(rows)
over.to_csv(d / "table_overhead.csv", index=False)

def markdown(df):
    fmt = lambda v: f"{v:.2f}" if isinstance(v, float) else str(v)
    lines = ["| " + " | ".join(df.columns) + " |", "|" + "---|" * len(df.columns)]
    lines += ["| " + " | ".join(map(fmt, r)) + " |" for r in df.astype(object).itertuples(index=False)]
    return "\n".join(lines)

(d / "tables.md").write_text("## Sobrecarga\n\n" + markdown(over) + "\n\n## Payload e entropia\n\n"
                             + markdown(pay) + "\n", encoding="utf-8")

profiles = list(pay["profile"].unique())
colors = {"direct": "#0072B2", "middleware": "#D55E00"}

def save(fig, name):
    fig.tight_layout()
    fig.savefig(d / name, dpi=300)
    plt.close(fig)

# Latência p50 e p95 vs. concorrência, um painel por (perfil, n)
sizes = sorted(runs["n"].unique())
fig, axes = plt.subplots(len(profiles), len(sizes), figsize=(4 * len(sizes), 3 * len(profiles)), squeeze=False)
for i, prof in enumerate(profiles):
    for j, n in enumerate(sizes):
        ax = axes[i][j]
        for path, color in colors.items():
            s = summary[(summary["profile"] == prof) & (summary["n"] == n) & (summary["path"] == path)]
            ax.plot(s["concurrency"], s["p50_ms"], "o-", color=color, label=f"{path} p50")
            ax.plot(s["concurrency"], s["p95_ms"], "s--", color=color, label=f"{path} p95")
        ax.set(title=f"{prof}, n={n}", xlabel="concorrência", ylabel="latência (ms)")
axes[0][0].legend(fontsize=7)
save(fig, "fig_latency.png")

# Tamanho e entropia no maior n
big = pay[pay["n"] == pay["n"].max()].set_index("profile")
for cols, ylabel, name in [(["S_orig", "S_trans"], "bytes", "fig_payload.png"),
                           (["H_orig", "H_trans"], "H(X), soma por atributo (bits)", "fig_entropy.png")]:
    fig, ax = plt.subplots(figsize=(6, 4))
    big[cols].plot.bar(ax=ax, color=list(colors.values()), rot=0)
    ax.set(ylabel=ylabel, xlabel="perfil", title=f"n = {pay['n'].max()}")
    save(fig, name)
print("Tabelas e gráficos em", d)
