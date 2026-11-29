# Fase 5 – Testes funcionais e de segurança

Registo do que foi feito na Fase 5 (tarefa 17 do [plano](../PLANO_PARTE2.md)), das decisões tomadas e porquê. Serve de base ao capítulo de testes do relatório da Parte 2.

## Objetivo

Verificar automaticamente, com `pytest`, que o middleware cumpre os requisitos de privacidade e segurança da Parte 1 (secção 2.3): cada perfil recebe exatamente o previsto, os ataques óbvios falham e o sistema falha fechado.

A Fase 3 já trazia testes unitários e de integração para cada componente. A Fase 5 completa-os com **testes ponta a ponta** (middleware e backend reais em memória via `httpx.ASGITransport`) e com cenários de ataque.

## O que foi implementado

| Ficheiro | Conteúdo | N.º |
|---|---|---|
| [`tests/test_perfis.py`](../tests/test_perfis.py) | Contrato exato de cada perfil: conjunto de campos e valores, comparados registo a registo com `backend.dados.gerar_clientes` | 8 |
| [`tests/test_seguranca.py`](../tests/test_seguranca.py) | Perfil forjado, token de outro emissor, `k_min` via API, falha a meio da lista, logs sem PII, backend inacessível diretamente | 13 |
| [`tests/conftest.py`](../tests/conftest.py) | Isola os testes das variáveis `RISCO_ATIVO` e `METRICAS_ENTROPIA` da shell de quem os corre | – |

## Cobertura dos pontos da tarefa 17

| Ponto do plano | Onde é verificado |
|---|---|
| Cada perfil recebe exatamente os campos e transformações previstos | `test_perfis.py`: administrador = dados do backend; analista = conjunto exato de 8 campos com valores iguais a `pseudonimizar`/`mascarar`/`generalizar` aplicados ao original (lista e item); público = exatamente as 3 agregações, iguais a `agregar_registos` sobre os originais |
| Token ausente, inválido, expirado ou adulterado é rejeitado | `test_auth.py` (Fase 3, 23 testes) + `test_seguranca.py::test_token_assinado_com_outro_segredo...` (token `administrador` forjado com outro segredo → 401) |
| `?perfil=admin` ou cabeçalho forjado não tem efeito | `test_auth.py::test_ignora_perfil_em_parametro_ou_cabecalho` (Fase 3) + `test_seguranca.py::test_perfil_forjado_*` ponta a ponta (público continua a receber só agregados; analista continua sem nome/morada) |
| Campos novos no backend não são expostos | `test_politicas.py` (administrador, Fase 3) + `test_perfis.py::test_analista_nao_recebe_campos_novos_do_backend` (`telefone`, `iban`) |
| Falha na política resulta em recusa, não no payload original | `test_politicas.py`/`test_transformadores.py` (Fase 3) + `test_seguranca.py::test_falha_a_meio_da_lista_nao_devolve_dados_parciais` (o 2.º de 3 registos tem uma data inválida → `403` sem nenhum dado dos outros 2) |
| Agregações abaixo de `k` não são divulgadas | `test_transformadores.py` (unitário, Fase 3) + `test_seguranca.py::test_agregacao_via_api_*` (distrito com 2 registos não aparece na contagem nem na média; todos os grupos < k → agregações vazias) |
| Os logs não contêm dados pessoais | `test_metricas.py` (Fase 3) + `test_seguranca.py::test_logs_nao_contem_dados_pessoais`: captura os logs reais (`caplog`) dos 3 perfis e dos erros 401/403/404, valida que cada registo só tem chaves de metadados e que nenhum nome, email, NIF, morada ou token aparece |
| O backend não é acessível diretamente | `test_backend.py` (Fase 2) + `test_seguranca.py::test_backend_rejeita_*` (JWT válido sem `X-Backend-Key` → 401; chave vazia, errada ou truncada → 401) e interfaces locais por defeito |

## Correção feita durante a Fase 5

Ao correr o middleware a sério (`python -m middleware.app`), verificou-se que o **access log do uvicorn** registava o IP do cliente e o caminho de cada pedido (`127.0.0.1:54320 - "GET /clientes/1"`). O endereço IP é um dado pessoal no RGPD, por isso o access log foi desligado em `middleware/app.py` (`access_log=False`). As métricas próprias (`middleware.metricas`) já registam o necessário sem PII. A regressão é coberta por `test_seguranca.py::test_access_log_do_uvicorn_desligado_no_middleware`.

## Decisões e justificação

| Decisão | Alternativa considerada | Porquê |
|---|---|---|
| Comparar valores exatos com o dataset original | Verificar só a presença ou ausência de campos | Deteta transformações erradas (ex.: máscara com o tamanho errado), não só campos em falta |
| Backend real em memória (`ASGITransport`) para os contratos | `MockTransport` com dados fixos | Testa a cadeia completa com os dados sintéticos reais |
| `MockTransport` para os casos-limite (campos novos, grupos pequenos, dados inválidos) | Alterar o gerador do backend | Permite construir exatamente o caso que se quer provar |
| Validar as chaves de cada registo de log contra uma lista permitida | Procurar só palavras como "nome" ou "email" | Um campo novo nos logs com dados pessoais faz falhar o teste |
| `conftest.py` limpa `RISCO_ATIVO`/`METRICAS_ENTROPIA` | Confiar no ambiente de quem corre | Com `RISCO_ATIVO=1` exportado na shell, 9 testes que esperam a política normal falhavam |

## Testes

187 testes automáticos, todos a passar (`pytest`), também com `RISCO_ATIVO=1 METRICAS_ENTROPIA=0` exportados:

| Ficheiro | Fase | N.º |
|---|---|---|
| `tests/test_backend.py` | 2 | 22 |
| `tests/test_auth.py`, `test_encaminhamento.py`, `test_politicas.py`, `test_transformadores.py`, `test_resposta.py`, `test_metricas.py` | 3 | 65 |
| `tests/test_perfis.py`, `tests/test_seguranca.py` | 5 | 21 |
| `tests/test_entropia.py`, `tests/test_risco.py`, `tests/test_utilidade.py` | 4 | 79 |

## Limitações

- A garantia de que o backend só escuta em `127.0.0.1` é verificada pelo valor por defeito no código. O isolamento de rede real (firewall, contentores) fica para a validação da Fase 7.
- O campo `caminho` das métricas continua a incluir o ID do cliente nos pedidos individuais (limitação já identificada na Fase 3).
- Um pedido `publico` a `/clientes/{id}` contacta o backend antes de ser recusado com `403`, e a métrica regista `s_orig > 0` com `delta_d = 100`. O comportamento vem da Fase 3 e não expõe dados, mas deve ser tido em conta na interpretação dos benchmarks da Fase 6.

## Como reproduzir

```powershell
.venv\Scripts\Activate.ps1
pytest -v                                         # todos os testes
pytest -v tests/test_perfis.py tests/test_seguranca.py   # só os da Fase 5
```
