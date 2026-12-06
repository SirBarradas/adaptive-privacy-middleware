# adaptive-privacy-middleware

**Middleware Adaptativo de Privacidade e Redução de Dados em Sistemas de Informação**
Segurança de Redes e Sistemas de Informação – ISCTE

Middleware (proxy) de segurança em Python que se coloca entre os clientes e um backend REST. Para cada pedido:

1. valida o token JWT e extrai dele o perfil do utilizador;
2. encaminha o pedido ao backend e recebe a resposta completa;
3. aplica a política de privacidade do perfil (manter, omitir, mascarar, pseudonimizar, generalizar, agregar);
4. adapta a política ao risco do contexto R(t), tornando-a mais restritiva quando o risco é elevado;
5. devolve só o que o perfil pode ver e regista métricas de redução de dados, sem dados pessoais.

> ⚠️ O projeto usa apenas **dados sintéticos**, gerados com Faker. Nenhum dado pessoal real.

## Cenário

O **Banco Exemplo** (fictício) guarda o registo dos seus clientes num sistema central, o backend. Três tipos de consumidores pedem os mesmos dados, e o middleware entrega a cada um só o que lhe compete:

| Perfil | Quem é | O que recebe |
|---|---|---|
| **Administrador** | Gestor de conta / back-office | Registo completo |
| **Analista** | Equipa de risco / marketing | Registos sem nome nem morada; `id` pseudonimizado; email e NIF mascarados; data de nascimento e código postal generalizados |
| **Público** | Parceiros / estatísticas | Só totais agregados por distrito e faixa etária; grupos com menos de `k = 5` clientes suprimidos |

O mesmo pedido, `GET /clientes`, sobre a mesma cliente:

```text
Administrador:  { "id": 1, "nome": "Joana Silva", "email": "joana.silva@exemplo.pt", "nif": "245678905",
                  "data_nasc": "1987-03-14", "morada": "Rua de Pinho, 12", "codigo_postal": "1050-123",
                  "concelho": "Lisboa", "distrito": "Lisboa", "saldo": 1520.75 }

Analista:       { "id": "a91f3c…", "email": "j**********@exemplo.pt", "nif": "*****8905", "data_nasc": "1987",
                  "codigo_postal": "1050", "concelho": "Lisboa", "distrito": "Lisboa", "saldo": 1520.75 }

Público:        { "clientes_por_distrito": { "Lisboa": 23, "Porto": 18, … },
                  "clientes_por_faixa_etaria": { "18-29": 15, "30-44": 31, … },
                  "saldo_medio_por_distrito": { "Lisboa": 2140.30, … } }
```

Esquema completo do recurso em [`docs/recurso-clientes.md`](docs/recurso-clientes.md).

## Arquitetura

```mermaid
flowchart LR
    C["Cliente<br/>(token JWT)"] -->|"GET /clientes<br/>Authorization: Bearer …"| M
    subgraph M["Middleware · 127.0.0.1:8000"]
        direction TB
        A["1. Autenticação<br/>JWT HS256 → perfil"] --> R["2. Risco R(t)<br/>origem, horário, finalidade"]
        R --> P["3. Motor de políticas<br/>normal ou restrita"]
        P --> T["4. Transformadores<br/>/ agregação k_min"]
        T --> L["5. Métricas<br/>S, ∆D, H(X), U (sem PII)"]
    end
    M -->|"X-Backend-Key"| B["Backend de teste<br/>127.0.0.1:8001"]
    B -->|"resposta completa"| M
    M -->|"resposta transformada"| C
```

- **Autorização antes de tudo:** sem token válido (401) ou com perfil sem política (403), o backend nunca é contactado.
- **Perfil só a partir do token:** `?perfil=admin` ou cabeçalhos forjados não têm efeito.
- **Omissão por defeito:** um campo novo no backend que não esteja na política nunca é exposto.
- **Fail-closed:** política inválida, chave em falta ou erro de transformação resultam em recusa, nunca no payload original nem em dados parciais.
- **Backend protegido:** só escuta em `127.0.0.1` e exige a chave partilhada `X-Backend-Key`.
- **Componente adaptativo:** quando R(t) ultrapassa o limiar (0,5), aplica-se a variante restrita da política, validada no arranque para nunca expor mais do que a normal e para manter a utilidade U ≥ U_min.

Detalhes por componente em [`docs/fase3-middleware.md`](docs/fase3-middleware.md) e [`docs/fase4-adaptativo.md`](docs/fase4-adaptativo.md).

## Estado do projeto

| Fase | Estado |
|---|---|
| 0–1 · Preparação e definições | ✅ |
| 2 · Backend de teste | ✅ |
| 3 · Núcleo do middleware | ✅ |
| 4 · Componente adaptativo (H(X), R(t), U) | ✅ |
| 5 · Testes funcionais e de segurança | ✅ |
| 6 · Benchmarks e comparativos | ✅ |
| 7 · Validação do protótipo (lacunas corrigidas com 30 testes novos) | ✅ |
| 8 · Repositório e reprodutibilidade | ✅ |
| 9 · Relatório e vídeo | Por fazer |

Plano detalhado em [`PLANO_PARTE2.md`](PLANO_PARTE2.md).

## Estrutura do repositório

| Pasta | Conteúdo |
|---|---|
| [`backend/`](backend/) | Backend de teste: API `/clientes` com dados sintéticos, só acessível pelo middleware |
| [`middleware/`](middleware/) | Autenticação, encaminhamento, políticas, transformadores, resposta, métricas, entropia, risco e utilidade |
| [`policies/`](policies/) | [`politicas.yaml`](policies/politicas.yaml): ações por campo e perfil, variantes restritas, parâmetros de R(t) e U |
| [`tests/`](tests/) | 224 testes `pytest` (funcionais, de segurança e dos scripts de benchmark) |
| [`benchmarks/`](benchmarks/) | Scripts de benchmark, configuração e resultados (CSV, tabelas, gráficos) |
| [`scripts/`](scripts/) | [`gerar_token.py`](scripts/gerar_token.py): emite tokens JWT de teste |
| [`docs/`](docs/) | Documentação técnica e registo de cada fase (ver [Documentação](#documentação)) |
| [`report/part1/`](report/part1/) | Relatório da Parte 1 (teórica), em LaTeX |
| [`report/part2/`](report/part2/) | Relatório da Parte 2 (prática), em LaTeX |

## Instalação

Requer **Python 3.13**. Todos os comandos deste README são para o **Windows PowerShell** e correm a partir da raiz do repositório:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Se o PowerShell bloquear a ativação: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.

| Pacote | Uso |
|---|---|
| FastAPI + Uvicorn | Backend de teste e middleware |
| httpx | Encaminhamento middleware → backend; clientes de benchmark |
| httpx2 | Cliente usado pelo `TestClient` nos testes |
| PyJWT | Validação dos tokens e extração do perfil |
| PyYAML | Leitura das políticas |
| python-dotenv | Leitura dos segredos locais do `.env` |
| Faker | Dados sintéticos |
| pytest | Testes |
| psutil | CPU e memória nos benchmarks |

## Configuração

Copiar o modelo para `.env` (que nunca vai para o Git):

```powershell
copy .env.example .env
```

No `.env`, **preencher as três chaves** (`JWT_SECRET`, `PSEUDONIM_KEY`, `BACKEND_KEY`) com um valor aleatório diferente para cada uma. No modelo têm só o marcador `<gerar>`: backend e middleware recusam arrancar com chaves de menos de 32 caracteres, e a `PSEUDONIM_KEY`, se estiver definida, segue a mesma regra. Nunca reutilizar chaves que tenham sido publicadas no Git.

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

| Variável | Por defeito | Significado |
|---|---|---|
| `JWT_SECRET` | — (obrigatória) | Segredo para assinar e validar os tokens (HS256) |
| `PSEUDONIM_KEY` | — (obrigatória para o analista) | Chave HMAC-SHA256 da pseudonimização |
| `BACKEND_KEY` | — (obrigatória) | Chave partilhada middleware → backend |
| `RISCO_ATIVO` | `0` no código, `1` no `.env.example` | Aplica a variante restrita quando R(t) > limiar |
| `METRICAS_ENTROPIA` | `1` | Calcula H(X) nas métricas (`0` para isolar o seu custo) |
| `BACKEND_N_REGISTOS` | `100` | N.º de clientes sintéticos (10, 100, 1 000, 10 000) |
| `BACKEND_HOST` / `BACKEND_PORT` | `127.0.0.1` / `8001` | Endereço do backend |
| `MIDDLEWARE_HOST` / `MIDDLEWARE_PORT` | `127.0.0.1` / `8000` | Endereço do middleware |
| `BACKEND_URL` | `http://127.0.0.1:8001` | URL do backend usado pelo middleware |
| `POLICIES_PATH` | `policies/politicas.yaml` | Ficheiro de políticas |

Sem `JWT_SECRET`, `BACKEND_KEY` ou com uma política inválida, os serviços recusam-se a arrancar (*fail-closed*).

## Execução

São precisos dois terminais, ambos com o `.venv` ativo e na raiz do repositório.

**Terminal 1, backend** (`127.0.0.1:8001`):

```powershell
python -m backend.app
```

**Terminal 2, middleware** (`127.0.0.1:8000`):

```powershell
python -m middleware.app
```

### Demonstração: o mesmo pedido com os três perfis

Num terceiro terminal:

```powershell
.venv\Scripts\Activate.ps1
$admin    = python scripts/gerar_token.py administrador
$analista = python scripts/gerar_token.py analista
$publico  = python scripts/gerar_token.py publico

# Mesmo pedido, três respostas diferentes
curl.exe -H "Authorization: Bearer $admin"    -H "X-Finalidade: gestao_clientes"     http://127.0.0.1:8000/clientes/1
curl.exe -H "Authorization: Bearer $analista" -H "X-Finalidade: analise_estatistica" http://127.0.0.1:8000/clientes/1
curl.exe -H "Authorization: Bearer $publico"  -H "X-Finalidade: analise_estatistica" http://127.0.0.1:8000/clientes

# O público só recebe agregados: um registo individual é recusado (403) antes de chegar ao backend
curl.exe -i -H "Authorization: Bearer $publico" http://127.0.0.1:8000/clientes/1

# Sem token, ou com token adulterado: 401, sem contactar o backend
curl.exe -i http://127.0.0.1:8000/clientes
curl.exe -i -H "Authorization: Bearer $($admin)x" http://127.0.0.1:8000/clientes

# Perfil forjado no pedido: ignorado (continua a receber a resposta do analista)
curl.exe -H "Authorization: Bearer $analista" "http://127.0.0.1:8000/clientes/1?perfil=administrador"

# Acesso direto ao backend sem a chave: 401
curl.exe -i http://127.0.0.1:8001/clientes

# Métricas por perfil (latência, S_orig, S_trans, ∆D, H(X), R(t), U): só administrador
curl.exe -H "Authorization: Bearer $admin" http://127.0.0.1:8000/metricas
```

### Demonstração: componente adaptativo R(t)

R(t) soma os pesos dos fatores de risco presentes: origem fora das redes de confiança (0,4), fora do horário 08h–20h (0,3) e `X-Finalidade` ausente ou desconhecida (0,3). A variante restrita aplica-se quando R(t) > 0,5, ou seja, só com **dois** fatores. Em `127.0.0.1` e durante o dia, a falta de finalidade sozinha dá R(t) = 0,3 e não chega.

Para a ver a qualquer hora, arrancar o middleware com uma cópia da política com o limiar mais baixo (no terminal 2, em vez do comando normal):

```powershell
(Get-Content policies/politicas.yaml -Encoding utf8) -replace 'limiar: 0.5', 'limiar: 0.2' | Set-Content "$env:TEMP\politicas-demo.yaml" -Encoding utf8
$env:POLICIES_PATH = "$env:TEMP\politicas-demo.yaml"; $env:RISCO_ATIVO = "1"
python -m middleware.app
```

```powershell
# Sem finalidade: variante restrita (só id pseudonimizado, ano de nascimento, distrito e saldo)
curl.exe -H "Authorization: Bearer $analista" http://127.0.0.1:8000/clientes/1

# Com finalidade válida: política normal do analista
curl.exe -H "Authorization: Bearer $analista" -H "X-Finalidade: analise_estatistica" http://127.0.0.1:8000/clientes/1
```

No fim, fechar esse terminal ou correr `Remove-Item Env:POLICIES_PATH, Env:RISCO_ATIVO` para voltar à política normal.

### Notas

Com `BACKEND_N_REGISTOS=10` (o valor do `.env.example`), quase todos os grupos do perfil público ficam abaixo de `k_min = 5` e aparecem vazios (`{}`): é a supressão a funcionar. Com `BACKEND_N_REGISTOS=100` já aparecem vários distritos.

No Windows PowerShell usar `curl.exe` e não `curl`, que é um atalho para `Invoke-WebRequest`. Se os acentos aparecerem mal no ecrã, correr `[Console]::OutputEncoding = [Text.Encoding]::UTF8`.

Utilizadores, formato dos tokens e casos inválidos em [`docs/utilizadores-tokens.md`](docs/utilizadores-tokens.md).

## Testes

```powershell
pytest            # 224 testes (os 7 dos benchmarks são saltados sem as dependências de benchmark)
pytest -v         # com o nome de cada teste
```

Os testes correm em memória e não precisam do backend nem do middleware a correr. Cobrem, entre outros:

- os campos e valores exatos que cada perfil recebe, comparados registo a registo com os dados originais;
- tokens ausentes, inválidos, expirados, adulterados, com `alg: none` ou de outro emissor;
- perfis forjados em parâmetros ou cabeçalhos;
- campos novos no backend que não são expostos;
- falhas de política ou de transformação que resultam em recusa, sem dados parciais;
- agregações abaixo de `k_min` suprimidas;
- logs e métricas sem dados pessoais (o caminho fica `/clientes/{id}`, sem o ID do cliente);
- pedidos do público a registos individuais recusados antes do encaminhamento;
- segredos fracos ou por substituir recusados no arranque;
- os scripts de benchmark ([`test_benchmarks.py`](tests/test_benchmarks.py)).
- backend inacessível sem a chave;
- R(t), H(X) e U, incluindo variantes restritas inválidas.

Lista completa em [`docs/fase5-testes.md`](docs/fase5-testes.md); os testes acrescentados na Fase 7 estão em [`docs/fase7-validacao.md`](docs/fase7-validacao.md).

## Benchmarks

Compara o **acesso direto ao backend** com o **acesso através do middleware**, para os 3 perfis, 4 volumes (10 a 10 000 registos) e 3 níveis de concorrência (1, 10, 50), com aquecimento e 10 repetições. O script arranca sozinho o backend e o middleware (portas 8100/8101), por isso não é preciso tê-los a correr.

```powershell
pip install -r benchmarks/requirements-benchmark.txt
python benchmarks/benchmark.py --rapido     # ensaio curto
python benchmarks/benchmark.py              # medição completa (demorada)
python benchmarks/analyze.py                # tabelas e gráficos em benchmarks/results/
python benchmarks/analyze.py --dir benchmarks/results/rapido   # o mesmo para o ensaio curto
```

Configuração em [`benchmarks/config.json`](benchmarks/config.json).

### Principais resultados

**Redução de dados** (10 000 registos):

| Perfil | S_orig | S_trans | Redução (∆D) | H(X) antes → depois |
|---|---|---|---|---|
| Administrador | 2,33 MB | 2,33 MB | 0 % | 114,4 → 114,4 bits |
| Analista | 2,33 MB | 1,80 MB | 22,7 % | 114,4 → 69,5 bits |
| Público | 2,33 MB | 880 B | 99,96 % | 114,4 → 0 bits |

**Custo em latência** (média, sobrecarga do middleware com concorrência 1):

| Perfil | n = 10 | n = 100 | n = 1 000 | n = 10 000 |
|---|---|---|---|---|
| Administrador | +4,4 ms | +6,0 ms | +19,9 ms | +172 ms |
| Analista | +4,9 ms | +6,9 ms | +27,9 ms | +240 ms |
| Público | +4,5 ms | +5,5 ms | +14,0 ms | +105 ms |

Até 100 registos o custo é de poucos milissegundos. A partir de 1 000 registos com concorrência, o middleware (um só processo) satura um núcleo e torna-se o gargalo. Análise completa em [`docs/fase6-benchmarks.md`](docs/fase6-benchmarks.md); tabelas e gráficos em [`benchmarks/results/`](benchmarks/results/).

## Documentação

| Documento | Conteúdo |
|---|---|
| [`docs/recurso-clientes.md`](docs/recurso-clientes.md) | Cenário, esquema do recurso e transformação esperada por perfil |
| [`docs/utilizadores-tokens.md`](docs/utilizadores-tokens.md) | Utilizadores de teste, formato dos tokens, casos inválidos |
| [`policies/README.md`](policies/README.md) | Formato das políticas, ações e agregações |
| [`docs/fase0-1-preparacao.md`](docs/fase0-1-preparacao.md) | Fases 0–1: estrutura, ambiente, definições |
| [`docs/fase2-backend.md`](docs/fase2-backend.md) | Fase 2: backend de teste |
| [`docs/fase3-middleware.md`](docs/fase3-middleware.md) | Fase 3: núcleo do middleware |
| [`docs/fase4-adaptativo.md`](docs/fase4-adaptativo.md) | Fase 4: H(X), R(t) e U |
| [`docs/fase5-testes.md`](docs/fase5-testes.md) | Fase 5: testes funcionais e de segurança |
| [`docs/fase6-benchmarks.md`](docs/fase6-benchmarks.md) | Fase 6: benchmarks e interpretação |
| [`docs/fase7-validacao.md`](docs/fase7-validacao.md) | Fase 7: requisitos, ameaças, limitações e reprodução a partir do README |
| [`docs/fase8-repositorio.md`](docs/fase8-repositorio.md) | Fase 8: fecho do repositório e reprodutibilidade |

Cada registo de fase inclui as decisões tomadas (com a alternativa e o porquê), os testes, os problemas encontrados e as limitações.

## Limitações

- **Mascaragem e pseudonimização não são anonimização:** os dados do analista continuam a ser dados pessoais (RGPD, art. 4.º, n.º 5).
- **As métricas** (∆D, H(X), R(t), U) descrevem o comportamento técnico e **não provam conformidade legal**.
- **Há custo de latência**, que cresce com o volume de registos.
- **R(t) e U são modelos simplificados**, não calibrados com dados reais.
- **Sem TLS** entre componentes, **sem rotação de chaves** e **sem redundância** (ponto único de falha).

Discussão completa em [`docs/fase7-validacao.md`](docs/fase7-validacao.md).
