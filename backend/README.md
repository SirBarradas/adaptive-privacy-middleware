# backend

Backend de teste: o sistema central de clientes do **Banco Exemplo** (fictício), com dados sintéticos. Esquema e cenário em [`docs/recurso-clientes.md`](../docs/recurso-clientes.md).

| Ficheiro | Conteúdo |
|---|---|
| [`dados.py`](dados.py) | Gerador de clientes sintéticos (Faker `pt_PT`, semente fixa, reprodutível) |
| [`app.py`](app.py) | API REST: `GET /clientes`, `GET /clientes/{id}` |

## Executar

A partir da raiz do repositório, com o `.env` configurado (ver [`.env.example`](../.env.example)):

```powershell
python -m backend.app
```

| Variável | Por defeito | Significado |
|---|---|---|
| `BACKEND_KEY` | — (obrigatória, ≥ 32 caracteres) | Chave partilhada com o middleware |
| `BACKEND_N_REGISTOS` | `100` | N.º de clientes gerados no arranque (10, 100, 1000, 10000) |
| `BACKEND_HOST` | `127.0.0.1` | Interface onde escuta |
| `BACKEND_PORT` | `8001` | Porta |

Os dados são gerados uma vez no arranque e a lista é serializada uma só vez, para que os benchmarks meçam o middleware e não o backend. Para mudar o volume, reiniciar com outro `BACKEND_N_REGISTOS`.

## Pedidos de exemplo

Com o backend a correr em `127.0.0.1:8001`, substitua a chave abaixo pelo valor definido em `BACKEND_KEY`.

### Listar todos os clientes

```powershell
$key = "substituir-pelo-valor-de-BACKEND_KEY"
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8001/clientes" `
  -Method Get `
  -Headers @{ "X-Backend-Key" = $key }
```

Resposta válida: `200 OK` e uma lista de objetos com os campos `id`, `nome`, `email`, `nif`, `data_nasc`, `morada`, `codigo_postal`, `concelho`, `distrito` e `saldo`.

Exemplo de fragmento da resposta:

```json
[
  {
    "id": 1,
    "nome": "Inês exemplo",
    "email": "ines.exemplo@exemplo.pt",
    "nif": "123456789",
    "data_nasc": "1990-01-01",
    "morada": "Rua de exemplo",
    "codigo_postal": "1000-123",
    "concelho": "Lisboa",
    "distrito": "Lisboa",
    "saldo": 1234.56
  }
]
```

Os valores reais são gerados e podem ser consultados com o pedido acima.

### Obter um cliente pelo ID

```powershell
$key = "substituir-pelo-valor-de-BACKEND_KEY"
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8001/clientes/7" `
  -Method Get `
  -Headers @{ "X-Backend-Key" = $key }
```

Resposta válida: `200 OK` e o cliente cujo `id` é `7`. Os IDs começam em `1` e terminam em `BACKEND_N_REGISTOS`.

Exemplo de resposta:

```json
{
  "id": 7,
  "nome": "Maria exemplo",
  "email": "maria.exemplo@exemplo.pt",
  "nif": "200000008",
  "data_nasc": "1985-06-15",
  "morada": "Rua de exemplo, 7",
  "codigo_postal": "1000-123",
  "concelho": "Lisboa",
  "distrito": "Lisboa",
  "saldo": 987.65
}
```

Os valores reais são gerados pelo backend; estes exemplos têm apenas de ilustrar o esquema da resposta.

ID fora do intervalo:

```powershell
Invoke-RestMethod `
  -Uri "http://127.0.0.1:8001/clientes/999" `
  -Method Get `
  -Headers @{ "X-Backend-Key" = $key }
```

Resposta esperada: `404 Not Found` com `{"erro":"Não encontrado"}`.

## Acesso só pelo middleware

Duas camadas:

1. **Rede:** escuta apenas em `127.0.0.1`, por isso não é acessível a partir de outras máquinas.
2. **Chave partilhada:** todos os pedidos (incluindo caminhos inexistentes) exigem o cabeçalho `X-Backend-Key` igual a `BACKEND_KEY`, comparado em tempo constante. Sem a chave, a resposta é `401 {"erro": "Não autorizado"}`, sem detalhes internos.

Também não arranca sem `BACKEND_KEY` ou com uma chave de menos de 32 caracteres, como o marcador `<gerar>` do `.env.example` (*fail-closed*), não expõe `/docs` nem `/openapi.json` e não envia o cabeçalho `server`.

No benchmark "acesso direto vs. middleware" (Fase 6), o cenário direto envia a chave diretamente ao backend, simulando um sistema sem camada de privacidade.
