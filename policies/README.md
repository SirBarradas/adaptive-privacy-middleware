# policies

Políticas de privacidade por recurso e perfil, em [`politicas.yaml`](politicas.yaml).

## Perfis

| Perfil | Valor no token | Modo |
|---|---|---|
| Administrador | `administrador` | `registos`: recebe os registos com os campos autorizados |
| Operacional / Analista | `analista` | `registos`: identificadores pseudonimizados, campos confidenciais mascarados ou omitidos |
| Público / Terceiros | `publico` | `agregado`: só recebe agregações, nunca registos individuais |

## Ações por campo (modo `registos`)

| Ação | Parâmetros | Exemplo |
|---|---|---|
| `manter` | — | `Lisboa` → `Lisboa` |
| `omitir` | — | campo removido |
| `mascarar` | `manter_inicio`, `manter_fim`, `manter_dominio` | `245678905` → `*****8905` |
| `pseudonimizar` | — (HMAC-SHA256, chave em variável de ambiente) | `1` → `a91f…` |
| `generalizar` | `nivel`: `ano` (datas) ou `cp4` (código postal) | `1987-03-14` → `1987`; `1050-123` → `1050` |

## Agregações (modo `agregado`)

Cada agregação tem `nome`, `funcao` (`contagem` ou `media`), `agrupar_por` e, para `media`, o `campo`. Os grupos com menos de `k_min` registos são suprimidos.

## Componente adaptativo (Fase 4)

Ver [`docs/fase4-adaptativo.md`](../docs/fase4-adaptativo.md).

| Secção | Onde | Conteúdo |
|---|---|---|
| `risco` | raiz | `limiar` θ, `pesos` (`origem`, `horario`, `finalidade`, soma ≤ 1), `redes_confianca` (CIDR), `horario` (`inicio`, `fim`), `finalidades` aceites no cabeçalho `X-Finalidade` |
| `utilidade` | raiz | `pesos` por ação para U (`manter` = 1 e `omitir` = 0 são fixos) |
| `u_min` | perfil (`registos`) | utilidade mínima da variante restrita |
| `restrita` | perfil | variante aplicada quando R(t) > θ e `RISCO_ATIVO=1`; mesmo formato do perfil |

Validação no arranque (*fail-closed*):

- se existe a secção `risco`, todos os perfis têm de ter `restrita`;
- a variante restrita nunca pode expor mais do que a normal: só usa campos que a normal prevê, cada um com uma ação de peso menor ou igual (e, se o peso for igual, a mesma ação); no modo agregado, `k_min` ≥ e só agregações que a normal já tem;
- U(restrita) ≥ `u_min`.

## Regras gerais

- Campos não previstos na política são **omitidos por defeito**.
- Recurso ou perfil sem política, ou política inválida → **pedido recusado** (*fail-closed*).
- Nunca guardar aqui chaves nem segredos.
