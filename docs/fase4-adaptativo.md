# Fase 4 – Componente adaptativo

Registo do que foi feito na Fase 4 (tarefas 14 a 16 do [plano](../PLANO_PARTE2.md)), das decisões tomadas e porquê. Concretiza o Capítulo 4 (Formalização Matemática) do relatório da Parte 1 e serve de base ao capítulo de implementação do relatório da Parte 2.

## Objetivo

Passar de uma política estática por perfil para uma decisão adaptativa:

- medir a informação exposta com a **entropia de Shannon H(X)**, antes e depois da transformação;
- estimar o **risco do contexto R(t)** de cada pedido e, quando ultrapassa um limiar θ, aplicar uma variante **restrita** da política;
- garantir que essa variante mantém uma **utilidade mínima**, U ≥ U_min.

## O que foi implementado

| Ficheiro | Conteúdo |
|---|---|
| [`middleware/entropia.py`](../middleware/entropia.py) | H(X) por atributo e total (tarefa 14) |
| [`middleware/risco.py`](../middleware/risco.py) | Configuração e cálculo de R(t) e decisão R(t) > θ (tarefa 15) |
| [`middleware/utilidade.py`](../middleware/utilidade.py) | Pesos por ação, cálculo de U e verificação de U ≥ U_min (tarefa 16) |
| [`middleware/politicas.py`](../middleware/politicas.py) | Variantes `restrita`, `u_min` e secções `risco`/`utilidade`, validadas no arranque |
| [`middleware/app.py`](../middleware/app.py) | Cálculo de R(t) por pedido, escolha da variante, H(X)/U/R nas métricas |
| [`middleware/metricas.py`](../middleware/metricas.py) | Campos `risco`, `variante`, `utilidade`, `h_orig`, `h_trans` e resumo por perfil |
| [`policies/politicas.yaml`](../policies/politicas.yaml) | Parâmetros de R(t), pesos de U e variantes restritas dos 3 perfis |
| [`tests/test_entropia.py`](../tests/test_entropia.py) | 8 testes |
| [`tests/test_risco.py`](../tests/test_risco.py) | 48 testes (fatores, limiar, configuração inválida, integração na API) |
| [`tests/test_utilidade.py`](../tests/test_utilidade.py) | 23 testes (U, pesos e 16 casos de variante inválida) |

### Tarefa 14 – Entropia H(X)

- `entropia(valores)` aplica `H(X) = -Σ P(xᵢ) log₂ P(xᵢ)` sobre a distribuição empírica dos valores, ignorando `None`.
- `entropia_por_atributo(registos)` calcula H para cada atributo de uma lista de registos. `entropia_total` soma-as (é um limite superior, porque ignora correlações entre atributos).
- Convenções: um único registo não tem distribuição (H seria sempre 0), por isso `h` fica `None`. Uma resposta agregada não expõe atributos individuais, por isso `h_trans = 0`.
- Cada pedido regista `h_orig` (resposta do backend) e `h_trans` (resposta entregue). `METRICAS_ENTROPIA=0` desliga o cálculo para que os benchmarks da Fase 6 possam isolar o seu custo.

Resultado com 100 clientes sintéticos (execução real):

| Perfil | `h_orig` (bits) | `h_trans` (bits) | ∆D lista |
|---|---|---|---|
| administrador | 61,75 | 61,75 | 0 % |
| analista | 61,75 | 46,19 | 22,1 % |
| público | 61,75 | 0 | 98,5 % |

Observação útil para o relatório: a **pseudonimização não reduz a entropia do `id`**, porque cada cliente continua a ter um identificador único. Reduz a ligação à identidade real, mas não a capacidade de distinguir indivíduos. É coerente com o RGPD, onde dados pseudonimizados continuam a ser dados pessoais. Quem reduz H é a generalização (`data_nasc`, `codigo_postal`) e a omissão.

### Tarefa 15 – Risco do contexto R(t)

```
R(t) = w_origem · f_origem + w_horario · f_horario + w_finalidade · f_finalidade      fᵢ ∈ {0, 1}
```

| Fator | `fᵢ = 1` quando | Peso |
|---|---|---|
| `origem` | o IP de origem não pertence a `redes_confianca` (ou não é um IP válido) | 0,4 |
| `horario` | o pedido chega fora de `[08:00, 20:00)`, na hora local do servidor | 0,3 |
| `finalidade` | o cabeçalho `X-Finalidade` está ausente ou não é `gestao_clientes`, `analise_estatistica` ou `auditoria` | 0,3 |

- Com o limiar θ = 0,5, um fator isolado não chega para restringir. Origem externa com qualquer outro fator, ou horário e finalidade em conjunto, já levam à variante restrita.
- Os pesos têm de ser ≥ 0 e somar no máximo 1, por isso R(t) ∈ [0, 1]. Configuração inválida impede o arranque (*fail-closed*).
- **O risco só endurece a política.** A finalidade é declarada pelo cliente, mas declarar uma finalidade válida só evita a variante restrita: nunca dá mais do que a política normal do perfil.
- Ativação: `RISCO_ATIVO=1` (ou `criar_app(risco_ativo=True)`). Com `RISCO_ATIVO` ligado e sem secção `risco` na política, o middleware recusa-se a arrancar.
- As métricas registam `risco` e `variante` (`normal`/`restrita`), **nunca o IP de origem**.

### Tarefa 16 – Utilidade U ≥ U_min

- U de uma política em modo `registos` é a média dos pesos das ações dos seus campos: `manter` 1, `generalizar` 0,5, `pseudonimizar` 0,5, `mascarar` 0,25, `omitir` 0 (configuráveis em `utilidade.pesos`).
- No arranque, cada variante `restrita` é validada (*fail-closed*). Tem de:
  1. cumprir U ≥ `u_min` do perfil;
  2. ser pelo menos tão restritiva como a política normal, campo a campo: não pode expor campos que a normal não prevê, nem usar uma ação de peso maior, nem trocar por outra ação de peso igual;
  3. no modo agregado, ter `k_min` ≥ ao normal e só agregações que a normal já tem;
  4. usar o mesmo modo que a normal.
- Assim, "max 𝒫(∆D, H(X)) sujeito a U ≥ U_min" fica concretizado com dois níveis: sob risco elevado aplica-se a variante mais restritiva que ainda cumpre o mínimo de utilidade.

| Perfil | Normal | Restrita (R(t) > θ) | U normal → restrita | `u_min` |
|---|---|---|---|---|
| administrador | todos os campos | email/NIF mascarados, data/CP generalizados, morada omitida | 1,0 → 0,65 | 0,6 |
| analista | id pseudonimizado, email/NIF mascarados, data/CP generalizados | só id pseudonimizado, ano de nascimento, distrito e saldo | 0,5 → 0,3 | 0,3 |
| público | agregados com `k_min = 5` | mesmos agregados com `k_min = 10` | – | – |

Na execução real com 100 clientes, a variante restrita do público passou de 8 para 2 distritos divulgados (só os grupos com ≥ 10 clientes).

## Decisões e justificação

| Decisão | Alternativa considerada | Porquê |
|---|---|---|
| Fatores binários com pesos no YAML | Modelo probabilístico ou aprendido | Simples, explicável e configurável sem alterar código; o plano pede uma "função simples" |
| Dois níveis de política (normal/restrita) | Otimização contínua campo a campo | Previsível e verificável no arranque; cada variante é revista por uma pessoa |
| Validar no arranque que a restrita é ≤ normal | Confiar em quem escreve o YAML | Um erro na política nunca pode fazer o risco elevado expor mais dados |
| `RISCO_ATIVO` desligado por defeito no código (ligado no `.env.example`) | Sempre ligado | Desligado = comportamento exato da Fase 3 (nunca menos protetor); permite comparar com e sem adaptação nos benchmarks; mantém os testes da Fase 3 determinísticos |
| Relógio injetável (`relogio` em `criar_app`) | Ler sempre `datetime.now()` | Testes determinísticos do fator horário |
| Hora local do servidor | Fuso configurável (`zoneinfo`) | No Windows o `zoneinfo` precisa do pacote `tzdata`; evita uma dependência nova |
| H(X) como soma por atributo | Entropia conjunta dos registos | A conjunta é sempre log₂ n com IDs únicos e não distingue transformações |

## Limitações

- R(t) usa apenas três fatores binários. Não considera, por exemplo, a frequência de pedidos ou o histórico do utilizador.
- A finalidade é declarada pelo cliente. Só serve para não endurecer a política, nunca como prova de finalidade legítima (para isso seria necessário um claim assinado no token).
- O IP de origem é o da ligação TCP. Atrás de um proxy reverso seria preciso confiar em `X-Forwarded-For`, o que não foi implementado.
- U é uma medida estática da política e não é calculada para o modo agregado.
- H(X) soma entropias por atributo e ignora correlações. É uma medida de informação exposta, não de risco de reidentificação.

## Como reproduzir

```powershell
.venv\Scripts\Activate.ps1
pytest -v tests/test_entropia.py tests/test_risco.py tests/test_utilidade.py

# Execução real (com RISCO_ATIVO=1 no .env)
python -m backend.app
python -m middleware.app
$t = python scripts/gerar_token.py analista
curl.exe -H "Authorization: Bearer $t" -H "X-Finalidade: analise_estatistica" http://127.0.0.1:8000/clientes/1
curl.exe -H "Authorization: Bearer $t" http://127.0.0.1:8000/clientes/1     # sem finalidade: R(t) = 0,3
```

Sem finalidade, R(t) sobe para 0,3, mas **não** ultrapassa o limiar de 0,5: em `127.0.0.1` e entre as 08h e as 20h a resposta continua a ser a da política normal. A variante restrita só se aplica com dois fatores presentes (por exemplo, sem finalidade e fora de horas: 0,6). Para a demonstrar a qualquer hora, arrancar o middleware com uma cópia da política com `limiar: 0.2` (ver a secção "Demonstração: componente adaptativo R(t)" do [README](../README.md)).

O resultado de cada pedido (`risco`, `variante`, `utilidade`, `h_orig`, `h_trans`) pode ser consultado em `GET /metricas` com um token de administrador.
