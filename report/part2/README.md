# Relatório – Parte 2 (prática)

Relatório da Parte 2, no mesmo template LaTeX da Parte 1 (ver [`../part1/`](../part1/)): implementação, testes, resultados, validação e conclusões.

## Estrutura

Cada capítulo está num ficheiro próprio em [`capitulos/`](capitulos/), para que cada elemento possa editar o seu sem conflitos no Git. O [`report.tex`](report.tex) tem o preâmbulo da Parte 1 e inclui os capítulos por ordem.

| Ficheiro | Capítulo | Fase |
|---|---|---|
| `capitulos/01-introducao.tex` | Introdução | – |
| `capitulos/02-backend.tex` | Backend de Teste | 2 |
| `capitulos/03-middleware.tex` | Núcleo do Middleware | 3 |
| `capitulos/04-adaptativo.tex` | Componente Adaptativo | 4 |
| `capitulos/05-testes.tex` | Testes Funcionais e de Segurança | 5 |
| `capitulos/06-benchmarks.tex` | Benchmarks e Resultados | 6 |
| `capitulos/07-validacao.tex` | Validação do Protótipo | 7 |
| `capitulos/08-conclusoes.tex` | Conclusões e Trabalho Futuro | – |

As referências cruzadas entre capítulos usam as etiquetas `cap:intro`, `cap:backend`, `cap:middleware`, `cap:adaptativo`, `cap:testes`, `cap:benchmarks`, `cap:validacao` e `cap:conclusoes`.

## Compilar

Com TeX Live instalada em `C:\texlive\2026`, a partir da pasta `report/part2`:

```powershell
Set-Location report/part2
& "C:\texlive\2026\bin\windows\latexmk.exe" -pdf -interaction=nonstopmode -halt-on-error report.tex
```

As imagens ficam em [`images/`](images/) e as referências em [`references.bib`](references.bib) (as da Parte 1 e as novas).

## Figuras e números gerados a partir do código

A partir da raiz do repositório (requer `matplotlib`, incluído em `benchmarks/requirements-benchmark.txt`):

```powershell
python report/part2/images/gerar_figura_entropia.py           # Figura de H(X) por atributo (Capítulo 4)
python report/part2/scripts/medir_componente_adaptativo.py    # Tabelas de resultados do Capítulo 4
```
