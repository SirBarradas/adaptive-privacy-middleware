# Fase 8 – Repositório e reprodutibilidade

Registo do que foi feito na Fase 8 (tarefa 26 do [plano](../PLANO_PARTE2.md)) e da reprodução que fechou a Fase 7 (tarefa 25). Serve de base à secção de reprodutibilidade do relatório da Parte 2.

## Objetivo

Deixar o repositório num estado em que quem não escreveu o código consegue instalar, executar, testar e medir o protótipo seguindo só o README, e confirmar isso numa cópia limpa.

## O que foi feito

| Ficheiro | Alteração |
|---|---|
| [`README.md`](../README.md) | Reescrito: cenário, arquitetura (diagrama), estado por fase, estrutura, instalação, configuração (13 variáveis), execução com demonstração dos três perfis e dos casos recusados, demonstração de R(t), testes, benchmarks com resultados, índice da documentação e limitações. Todos os comandos são para o Windows PowerShell |
| [`.env.example`](../.env.example) | Só marcadores `<gerar>`, sem valores concretos, e instruções para gerar as chaves |
| [`SECURITY.md`](../SECURITY.md) | Política do projeto em vez do modelo do GitHub: âmbito, como reportar, limitações conhecidas e regras sobre segredos |
| [`benchmarks/README.md`](../benchmarks/README.md) | Ficheiros, instalação, comandos e opções, condições da medição, `config.json` e ficheiros de resultados |
| [`docs/README.md`](README.md) | Índice da documentação técnica |
| [`backend/app.py`](../backend/app.py), [`middleware/app.py`](../middleware/app.py) | Backend e `PSEUDONIM_KEY` passam a exigir chaves com pelo menos 32 caracteres, como já acontecia no middleware com `JWT_SECRET` e `BACKEND_KEY` |
| [`tests/test_segredos.py`](../tests/test_segredos.py) | 4 testes novos para estas verificações (224 testes no total) |
| [`docs/fase4-adaptativo.md`](fase4-adaptativo.md), [`docs/fase7-validacao.md`](fase7-validacao.md) | Correções: R(t) sem finalidade não chega ao limiar; números finais; secção 25 com a reprodução |

O que o plano pede na tarefa 26 e onde está:

| Pedido | Onde |
|---|---|
| Arquitetura, instalação, execução, testes, benchmarks | [`README.md`](../README.md) |
| `requirements.txt` | [`requirements.txt`](../requirements.txt), com versões fixas, mais [`benchmarks/requirements-benchmark.txt`](../benchmarks/requirements-benchmark.txt) |
| Resultados | [`benchmarks/results/`](../benchmarks/results/): CSV, tabelas e gráficos da medição completa |
| Documentação das políticas | [`policies/README.md`](../policies/README.md) e os comentários de [`politicas.yaml`](../policies/politicas.yaml) |

## Decisões e justificação

| Decisão | Alternativa considerada | Porquê |
|---|---|---|
| `requirements.txt` com versões fixas | `docker-compose` | O plano aceita qualquer um. São dois processos Python sem serviços externos, e um venv chega. O Docker acrescentava uma dependência e uma camada de rede que os benchmarks não mediram |
| Marcadores `<gerar>` mais a regra dos 32 caracteres | Chaves vazias | As duas opções impedem o arranque. O marcador deixa claro o que falta fazer, e a regra dos 32 caracteres também apanha chaves fracas escritas à mão |
| `PSEUDONIM_KEY` continua opcional | Obrigatória no arranque | Sem ela, o analista já recebe 403 (*fail-closed* no pedido) e os outros perfis funcionam. Só uma chave presente mas fraca é perigosa |
| Corrigir o README antes da reprodução | Testar o README antigo, como estava previsto | As falhas do README antigo eram evidentes e já estavam listadas. Testá-lo só as confirmaria e não encontraria nada de novo |
| Reprodução numa cópia dos ficheiros versionados | Clonar do GitHub | As alterações ainda não estavam publicadas. A cópia só com ficheiros versionados reproduz o que um clone daria |

## Reprodução e problemas encontrados

O resultado detalhado está na secção 25 de [`fase7-validacao.md`](fase7-validacao.md). Em resumo, a reprodução foi feita por João Barradas, que não programou o middleware, com os comandos do README executados à letra em PowerShell. Todos os passos funcionaram numa cópia limpa (Windows 11, Python 3.13.14): instalação, arranque, demonstração dos três perfis e dos casos recusados, R(t), 224 testes e benchmark rápido. A reprodução encontrou três problemas:

1. **O backend arrancava com `BACKEND_KEY=<gerar>`.** Quem enviasse esse valor no cabeçalho `X-Backend-Key` lia os dados sem filtro. A correção da Fase 7 só tinha posto a verificação no middleware. Corrigido no código, com testes.
2. **Uma `PSEUDONIM_KEY=<gerar>` era aceite.** Com uma chave conhecida e `id` sequenciais, os pseudónimos revertiam-se. Corrigido no código, com testes.
3. **A resposta do público com 10 registos parece vazia.** Isto é a supressão por `k_min = 5`, não um erro. Acrescentada uma nota ao README.

Há ainda um aviso de depreciação do `opentelemetry`, uma dependência indireta do FastAPI sem versão fixa. Não afeta os resultados.

## Limitações

- A reprodução foi feita por quem escreveu o backend de teste, na mesma máquina do desenvolvimento, embora numa pasta limpa. A medição completa dos benchmarks não foi repetida.
- Os comandos estão escritos só para o Windows PowerShell, o sistema usado pelo grupo. Noutros sistemas os passos são os mesmos, mas com outra sintaxe.
- As dependências indiretas não têm versão fixa, por isso uma instalação futura pode trazer versões diferentes.
- As chaves concretas publicadas antes no `.env.example` continuam no histórico do Git.

## Como reproduzir

Seguir o [README](../README.md) a partir de "Instalação". Para repetir a verificação da cópia limpa:

```powershell
pytest                                                    # 224 com as dependências de benchmark
python benchmarks/benchmark.py --rapido
python benchmarks/analyze.py --dir benchmarks/results/rapido
```
