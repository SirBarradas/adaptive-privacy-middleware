# Fase 3 – Núcleo do middleware

Registo do que foi feito na Fase 3 (tarefas 8 a 13 do [plano](../PLANO_PARTE2.md)), das decisões tomadas e porquê. Serve de base ao capítulo de implementação do relatório da Parte 2.

## Objetivo

Construir o núcleo do middleware de privacidade em FastAPI: autenticar o cliente a partir de um token JWT assinado, encaminhar o pedido autorizado ao backend, selecionar a política aplicável ao par `(recurso, perfil)` em modo *fail-closed* e transformar os dados antes de devolver a resposta.

## O que foi implementado

| Ficheiro | Conteúdo |
|---|---|
| [`middleware/app.py`](../middleware/app.py) | Aplicação FastAPI do middleware (`127.0.0.1:8000`) |
| [`middleware/auth.py`](../middleware/auth.py) | Autenticação JWT HS256 e extração do perfil (tarefa 8) |
| [`middleware/encaminhamento.py`](../middleware/encaminhamento.py) | Encaminhamento HTTP para o backend com `X-Backend-Key` (tarefa 9) |
| [`middleware/politicas.py`](../middleware/politicas.py) | Motor de políticas YAML, omissão por defeito e *fail-closed* (tarefa 10) |
| [`middleware/transformadores.py`](../middleware/transformadores.py) | Transformadores de privacidade e agregação com `k_min` (tarefa 11) |
| [`middleware/resposta.py`](../middleware/resposta.py) | Respostas HTTP uniformes, cabeçalhos de segurança e erros genéricos (tarefa 12) |
| [`middleware/metricas.py`](../middleware/metricas.py) | Registo estruturado e métricas de redução de dados (tarefa 13) |
| [`tests/test_auth.py`](../tests/test_auth.py) | 23 testes automáticos de autenticação e autorização |
| [`tests/test_encaminhamento.py`](../tests/test_encaminhamento.py) | 7 testes automáticos de encaminhamento |
| [`tests/test_politicas.py`](../tests/test_politicas.py) | 16 testes automáticos do motor de políticas |
| [`tests/test_transformadores.py`](../tests/test_transformadores.py) | 7 testes automáticos dos transformadores e integração por perfil |
| [`tests/test_resposta.py`](../tests/test_resposta.py) | 4 testes automáticos de respostas, cabeçalhos e erros |
| [`tests/test_metricas.py`](../tests/test_metricas.py) | 8 testes automáticos de registo, métricas e acesso a `/metricas` |

### Tarefa 8 – Autenticação e identificação do perfil

- Implementada em [`middleware/auth.py`](../middleware/auth.py) e aplicada globalmente num *middleware* HTTP em [`middleware/app.py`](../middleware/app.py).
- O token é extraído exclusivamente do cabeçalho `Authorization: Bearer <token>`. Parâmetros de *query* (ex.: `?perfil=admin`) ou cabeçalhos forjados são ignorados.
- Validação estrita com `PyJWT`:
  - Apenas o algoritmo `HS256` é aceite (rejeita `alg: none` e outros).
  - Verifica assinatura com `JWT_SECRET`, validade (`exp`), emissor (`iss = "apm-idp-teste"`), audiência (`aud = "adaptive-privacy-middleware"`) e `sub` não vazio.
  - Falha na validação → `401 {"erro": "Não autorizado"}` **sem contactar o backend**.
  - Token válido mas sem claim `perfil` ou com perfil desconhecido → `403 {"erro": "Proibido"}` **sem contactar o backend**.
- **Fail-closed:** sem `JWT_SECRET` definida, a aplicação recusa-se a arrancar.

### Tarefa 9 – Encaminhamento

- Implementado em [`middleware/encaminhamento.py`](../middleware/encaminhamento.py) com `httpx.AsyncClient` persistente gerido pelo `lifespan` da aplicação.
- Envia a chave partilhada no cabeçalho `X-Backend-Key` (`BACKEND_KEY`) para `BACKEND_URL` (por defeito `http://127.0.0.1:8001`).
- Endpoints expostos: `GET /clientes` e `GET /clientes/{cliente_id}`.
- Respostas `404` do backend são propagadas de forma genérica (`{"erro": "Não encontrado"}`).
- Falhas de rede, timeouts, JSON inválido ou erros `4xx`/`5xx` do backend (incluindo `401` interno por chave errada) são convertidos em `502 {"erro": "Serviço temporariamente indisponível"}` para não expor detalhes internos nem endereços do backend.
- **Fail-closed:** sem `BACKEND_KEY` definida, a aplicação recusa-se a arrancar.

### Tarefa 10 – Motor de políticas

- Implementado em [`middleware/politicas.py`](../middleware/politicas.py).
- `carregar_politicas()` lê [`policies/politicas.yaml`](../policies/politicas.yaml) (ou o caminho indicado em `POLICIES_PATH`) com `yaml.safe_load` e valida toda a estrutura no arranque: versão, recursos, perfis, modos (`registos` ou `agregado`), ações válidas, `k_min >= 1` e regras de agregação.
- Qualquer erro de leitura, sintaxe YAML ou esquema lança `ErroPolitica` (*fail-closed*), impedindo o arranque do middleware.
- `MotorPoliticas.obter_politica(recurso, perfil)` verifica a existência de política para o par `(recurso, perfil)` **antes** de contactar o backend; se não existir, o pedido é recusado com `403 {"erro": "Proibido"}`.
- **Omissão por defeito:** em modo `registos`, qualquer campo devolvido pelo backend que não esteja explicitamente declarado na política é omitido.
- Se a aplicação da política falhar após receber dados do backend (ex.: formato inesperado ou erro de transformação), o middleware devolve `403` e nunca devolve o payload original.

### Tarefa 11 – Transformadores

Implementados em [`middleware/transformadores.py`](../middleware/transformadores.py) e ligados ao motor de políticas em `criar_app()`:

| Ação | Comportamento | Exemplo (`analista` / `publico`) |
|---|---|---|
| `manter` | Devolve o valor original | `distrito`, `saldo`, `concelho` |
| `omitir` | Remove o campo do registo | `nome`, `morada` omitidos |
| `mascarar` | Oculta parte do texto preservando início, fim ou domínio | `email` (`j*********@exemplo.pt`), `nif` (`*****8905`) |
| `generalizar` | Reduz granularidade por `ano` (ISO date) ou `cp4` (código postal) | `1987-05-12` → `"1987"`, `1050-123` → `"1050"` |
| `pseudonimizar` | `HMAC-SHA256` determinístico (16 hex) com chave externa `PSEUDONIM_KEY` | `id: 1` → `"a91f..."` |
| `agregar` | Agrupa registos (`contagem` ou `media`) e suprime grupos com `< k_min` | `publico` (`k_min = 5`) por distrito e faixa etária |

- Se `PSEUDONIM_KEY` não estiver definida quando uma política exige `pseudonimizar`, o transformador falha fechado (`ErroPolitica` → `403`).
- Um perfil em modo `agregado` (como `publico`) só pode consultar listas (`GET /clientes`); pedidos a registos individuais (`GET /clientes/{id}`) são recusados com `403`.

### Tarefa 12 – Entrega da resposta

- Implementada em [`middleware/resposta.py`](../middleware/resposta.py) e aplicada globalmente pela aplicação em [`middleware/app.py`](../middleware/app.py).
- As respostas JSON declaram `application/json; charset=utf-8`. São também acrescentados `Cache-Control: no-store` e `X-Content-Type-Options: nosniff`.
- São removidos cabeçalhos internos ou que revelem tecnologia e infraestrutura: `Server`, `X-Powered-By`, `Via` e `X-Backend-Key`.
- Os erros são uniformizados num JSON com a forma `{"erro": "<mensagem>"}`. Erros de validação do pedido tornam-se `400`; erros HTTP mantêm o respetivo estado com uma mensagem genérica; exceções não tratadas tornam-se `500 {"erro": "Erro interno"}`.
- Respostas de erro do backend não expõem a resposta interna, detalhes da exceção nem endereço do backend. Os erros de encaminhamento são apresentados como `502 {"erro": "Serviço temporariamente indisponível"}`.

### Tarefa 13 – Registo e métricas

- Implementada em [`middleware/metricas.py`](../middleware/metricas.py), com registo dos pedidos no fluxo de autenticação e encaminhamento em [`middleware/app.py`](../middleware/app.py).
- Cada registo inclui timestamp UTC, perfil, recurso, caminho, código HTTP, latência em milissegundos, `S_orig`, `S_trans` e `delta_d`.
- `S_orig` e `S_trans` correspondem ao tamanho, em bytes, da representação JSON compacta UTF-8 dos dados antes e depois da política. A redução é calculada por `∆D = (S_orig - S_trans) / S_orig × 100`; quando `S_orig` é zero, `∆D` é zero.
- Os registos estruturados são emitidos como JSON no logger `middleware.metricas` e mantidos também num buffer circular em memória, com capacidade predefinida de 1 000 entradas. O buffer perde os registos mais antigos quando atinge o limite e não persiste após reiniciar a aplicação.
- O endpoint `GET /metricas` devolve `resumo` (contagens e médias por perfil) e `registos`. Só o perfil `administrador` lhe pode aceder; os restantes recebem `403`.
- As métricas não incluem o payload nem campos como nome, email, NIF ou morada. O campo `caminho` é registado tal como pedido e, em chamadas individuais, inclui o ID do cliente.

## Decisões e justificação

| Decisão | Alternativa considerada | Porquê |
|---|---|---|
| Validação estrita do YAML no arranque | Validar apenas no primeiro pedido | Garante comportamento *fail-closed* imediato se a política estiver corrompida ou ausente |
| Verificar `(recurso, perfil)` antes de chamar o backend | Chamar o backend primeiro e falhar depois | Evita tráfego e exposição desnecessária quando o perfil não tem política |
| Omitir por defeito campos não previstos no YAML | Manter campos novos por omissão | Garante minimização de dados mesmo que o backend passe a devolver novos atributos |
| `PSEUDONIM_KEY` fora do YAML (apenas em variável de ambiente) | Guardar a chave em `politicas.yaml` | Separa segredos criptográficos da configuração de políticas |
| HMAC-SHA256 truncado a 16 hex na pseudonimização | Hash simples sem chave (SHA-256) | Sem chave secreta, IDs numéricos pequenos seriam triviais de reverter por força bruta |
| Suprimir silenciosamente grupos com `< k_min` na agregação | Devolver grupo com valor `"< 5"` ou erro global | Evita divulgação de grupos pequenos mantendo a utilidade dos restantes grupos |
| Injetar `transport`, `politicas_path` e `pseudonim_key` em `criar_app()` | Ler sempre apenas variáveis de ambiente | Permite testes rápidos em memória (`ASGITransport`/`MockTransport`) sem abrir sockets |
| Uniformizar erros e remover cabeçalhos internos | Propagar as respostas originais do FastAPI/backend | Evita expor detalhes de implementação e infraestrutura |
| Manter métricas recentes num buffer limitado e emitir JSON estruturado | Guardar payloads ou manter registos ilimitados em memória | Permite observar latência e redução sem registar os dados pessoais da resposta e limita o uso de memória |

## Testes

53 testes automáticos para o middleware (75 no total com os 22 testes do backend), todos a passar (`pytest`):

| Ficheiro | O que verifica | N.º |
|---|---|---|
| `tests/test_auth.py` | Tokens válidos para os 3 perfis, rejeição de token ausente/inválido/expirado/`alg: none`/`iss`/`aud`/adulterado, perfil inválido, parâmetros `?perfil=` ignorados | 23 |
| `tests/test_encaminhamento.py` | Encaminhamento de `/clientes` e `/clientes/{id}`, propagação de `404`, recusa sem contactar backend em `401`, erro `502` sem detalhes internos, falha sem `BACKEND_KEY` | 7 |
| `tests/test_politicas.py` | Carregamento de `politicas.yaml`, rejeição *fail-closed* de YAML inválido/ausente, recurso/perfil desconhecido, omissão por defeito de campos novos, recusa sem contactar backend | 16 |
| `tests/test_transformadores.py` | `manter`, `omitir`, `mascarar`, `generalizar`, `pseudonimizar` determinístico e *fail-closed* sem chave, `agregar` respeitando `k_min`, resposta diferenciada para `administrador`, `analista` e `publico` | 7 |
| `tests/test_resposta.py` | Cabeçalhos de segurança, remoção de cabeçalhos internos, erros de validação/HTTP e resposta genérica para exceções | 4 |
| `tests/test_metricas.py` | Tamanho JSON e `∆D`, buffer e resumo por perfil, métricas de sucesso/erro sem payload, endpoint `/metricas` só para administrador | 8 |

## Limitações

- As métricas são mantidas apenas em memória (máximo de 1 000 registos) e não têm persistência nem exportação.
- O campo `caminho` nos registos de pedidos individuais inclui o ID do cliente; se esse identificador for considerado dado pessoal no contexto de utilização, deve ser removido ou pseudonimizado nos logs.
- A comunicação entre middleware e backend continua a ser HTTP local sem TLS.
- A pseudonimização determinística permite correlacionar o mesmo cliente entre pedidos diferentes enquanto `PSEUDONIM_KEY` não rodar.

## Como reproduzir

```powershell
.venv\Scripts\Activate.ps1
pytest -v                                # corre todos os testes (backend + middleware)
python -m middleware.app                 # arranca o middleware em 127.0.0.1:8000
```

Para gerar tokens de teste para cada perfil:

```powershell
python scripts/gerar_token.py administrador
python scripts/gerar_token.py analista
python scripts/gerar_token.py publico
```
