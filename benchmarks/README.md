# benchmarks

Compara o **acesso direto ao backend** com o **acesso através do middleware**, para cada perfil, volume de registos e nível de concorrência (tarefas 18 a 21). Desenho experimental e interpretação dos resultados em [`docs/fase6-benchmarks.md`](../docs/fase6-benchmarks.md).

| Ficheiro | Função |
|---|---|
| [`benchmark.py`](benchmark.py) | Arranca backend e middleware para cada volume, faz o aquecimento, as repetições e as medições |
| [`analyze.py`](analyze.py) | Gera tabelas (sobrecarga emparelhada com IC 95 %) e gráficos a partir dos CSV |
| [`config.json`](config.json) | Perfis, volumes, concorrência, pedidos e repetições |
| [`requirements-benchmark.txt`](requirements-benchmark.txt) | Dependências extra (numpy, scipy, pandas, matplotlib) |
| [`results/`](results/) | Resultados da medição completa |

## Instalação

A partir da raiz do repositório, com o `.venv` ativo:

```powershell
pip install -r benchmarks/requirements-benchmark.txt
```

## Executar

O script arranca e para sozinho o backend (porta **8101**) e o middleware (porta **8100**), por isso **não é preciso** ter os serviços a correr. As portas 8000/8001 da execução normal não são usadas.

```powershell
python benchmarks/benchmark.py --rapido     # ensaio curto (minutos), resultados em results/rapido/
python benchmarks/benchmark.py              # medição completa (demorada), resultados em results/
python benchmarks/analyze.py                # tabelas e gráficos a partir de results/
python benchmarks/analyze.py --dir benchmarks/results/rapido   # o mesmo para o ensaio curto
```

| Opção de `benchmark.py` | Efeito |
|---|---|
| `--rapido` | n ∈ {10, 100}, c ∈ {1, 10}, 50 pedidos por corrida, 10 de aquecimento, 2 repetições |
| `--entropia` | Liga o cálculo de H(X) no middleware (`METRICAS_ENTROPIA=1`), para medir o seu custo; por defeito fica desligado |
| `--config <ficheiro>` | Outro ficheiro de configuração |
| `--out <pasta>` | Outra pasta de resultados |

Durante a medição:

- os segredos vêm do `.env`; se faltarem, o script gera segredos temporários;
- `RISCO_ATIVO=0`, para que a política aplicada não dependa da hora a que se corre;
- as condições (perfil × concorrência) são executadas por ordem aleatória em cada repetição, com semente fixa.

## Configuração (`config.json`)

| Campo | Valor | Significado |
|---|---|---|
| `profiles` | administrador, analista, publico | Perfis medidos |
| `records` | 10, 100, 1000, 10000 | Volumes de registos do backend |
| `concurrency` | 1, 10, 50 | Pedidos em simultâneo |
| `requests_per_run` | 500 | Pedidos por corrida |
| `warmup_requests` | 50 | Pedidos de aquecimento (não contam) |
| `repetitions` | 10 | Repetições de cada condição |
| `seed` | 42 | Semente da ordem aleatória |

## Resultados (`results/`)

| Ficheiro | Conteúdo |
|---|---|
| `runs.csv` | Uma linha por corrida: latência média, p50, p95, pedidos/s, erros, CPU e memória (RSS média e pico) do middleware |
| `payload.csv` | `S_orig`, `S_trans`, ∆D, redução (%) e H(X) antes/depois, por perfil e volume |
| `raw.csv` | Latência de cada pedido. Gerado pelo `benchmark.py`, mas não incluído no repositório por ser muito grande |
| `environment.json` | Configuração usada, sistema operativo, Python, CPUs, RAM e data |
| `table_summary.csv`, `table_overhead.csv`, `tables.md` | Tabelas geradas pelo `analyze.py` |
| `fig_latency.png`, `fig_payload.png`, `fig_entropy.png` | Gráficos gerados pelo `analyze.py` |

Os resultados dependem da máquina: para comparar, usar sempre a mesma máquina e fechar outros programas pesados.
