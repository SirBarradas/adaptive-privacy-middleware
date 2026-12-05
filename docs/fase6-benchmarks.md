# Fase 6 – Benchmarks e comparativos

Registo da Fase 6 (tarefas 18 a 21 do [plano](../PLANO_PARTE2.md)). Compara o acesso direto ao backend com o acesso através do middleware, para medir o custo da mediação e o ganho em payload e exposição.

O middleware reduz o payload em 22,7 % (analista) e 99,96 % (público) com 10 000 registos, mas o custo em latência cresce com o volume e torna-se dominante a partir de 1 000 registos.

## 18. Scripts de benchmark

Optámos por um script próprio em `httpx`/`asyncio`, em vez de Locust, `wrk` ou `hey`, para recolher no mesmo procedimento a latência, o consumo do middleware, os tamanhos e a entropia.

| Ficheiro | Função |
|---|---|
| [`benchmarks/benchmark.py`](../benchmarks/benchmark.py) | Arranca backend e middleware para cada volume, faz o aquecimento, as repetições e as medições |
| [`benchmarks/analyze.py`](../benchmarks/analyze.py) | Tabelas, sobrecarga emparelhada com IC95% e gráficos |
| [`benchmarks/config.json`](../benchmarks/config.json) | Perfis, volumes, concorrência, pedidos e repetições |

Cada execução começa com 50 pedidos de aquecimento, que são descartados, e mede 500 pedidos. A carga é gerada em ciclo fechado: cada cliente virtual só envia um pedido depois de receber a resposta anterior. Os resultados aplicam-se, por isso, a este modelo de carga ([Schroeder et al., 2006](https://www.usenix.org/conference/nsdi-06/open-versus-closed-cautionary-tale)).

## 19. Desenho experimental

| Fator | Níveis |
|---|---|
| Caminho | direto (backend), middleware |
| Perfil | administrador, analista, publico |
| Registos (n) | 10, 100, 1 000, 10 000 |
| Concorrência (c) | 1, 10, 50 |
| Repetições | 10 |

Em cada repetição, a ordem das condições e dos dois caminhos é baralhada com uma semente fixa (42). O acesso direto usa a chave `X-Backend-Key`; o acesso mediado usa um token JWT de cada perfil. O componente de risco (`RISCO_ATIVO=0`) e o cálculo de H(X) dentro do middleware (`METRICAS_ENTROPIA=0`) ficaram desligados, para medir a política normal sem depender da hora do ensaio.

## 20. Métricas

- **Latência:** medida no cliente; média, p50 e p95 dos pedidos bem-sucedidos. A sobrecarga é a diferença emparelhada, em cada repetição, entre middleware e acesso direto, com IC95% (t de Student).
- **CPU e memória:** com `psutil`, sobre o processo do middleware e os seus filhos. CPU = tempo de CPU / tempo real (100 % = um núcleo); RSS médio e máximo, amostrado a cada 100 ms.
- **`S_orig`, `S_trans` e ∆D:** com `tamanho_json_bytes` de [`middleware/metricas.py`](../middleware/metricas.py); ∆D = `S_orig` − `S_trans`.
- **H(X):** com `entropia_total` e `entropia_resposta` de [`middleware/entropia.py`](../middleware/entropia.py), a mesma definição da [Fase 4](fase4-adaptativo.md).

## 21. Resultados

Medição de 5 de dezembro de 2026, em Windows 11, Python 3.13.17, 6 CPU lógicos e 15,8 GB de RAM, com cliente, backend e middleware na mesma máquina. Foram 360 000 pedidos medidos, com 4 falhas (3 no analista, n = 10 000, c = 10; 1 no público, n = 1 000, c = 50); a causa não ficou registada. Os ficheiros estão em [`benchmarks/results/`](../benchmarks/results/).

### Payload e exposição

| Perfil | n | S_orig (bytes) | S_trans (bytes) | ∆D (bytes) | Redução | H(X) antes (bits) | H(X) depois (bits) |
|---|---|---|---|---|---|---|---|
| administrador | 1 000 | 231 946 | 231 946 | 0 | 0 % | 88,56 | 88,56 |
| analista | 1 000 | 231 946 | 179 879 | 52 067 | 22,4 % | 88,56 | 59,73 |
| publico | 1 000 | 231 946 | 856 | 231 090 | 99,6 % | 88,56 | 0 |
| administrador | 10 000 | 2 329 959 | 2 329 959 | 0 | 0 % | 114,38 | 114,38 |
| analista | 10 000 | 2 329 959 | 1 801 786 | 528 173 | 22,7 % | 114,38 | 69,51 |
| publico | 10 000 | 2 329 959 | 880 | 2 329 079 | 99,96 % | 114,38 | 0 |

A redução do analista fica entre 21,6 % e 22,7 % em todos os volumes, porque a política atua campo a campo. No público, a resposta agregada quase não cresce com n (98 a 880 bytes). A H(X) do analista desce 39 % com 10 000 registos. O valor 0 do público resulta da convenção do projeto para respostas agregadas e não prova ausência de risco.

![Payload por perfil](../benchmarks/results/fig_payload.png)

![Entropia por perfil](../benchmarks/results/fig_entropy.png)

### Sobrecarga de latência (média, c = 1)

| Perfil | n = 10 | n = 100 | n = 1 000 | n = 10 000 |
|---|---|---|---|---|
| administrador | +4,4 ms | +6,0 ms | +19,9 ms | +172,1 ms |
| analista | +4,9 ms | +6,9 ms | +27,9 ms | +239,6 ms |
| publico | +4,5 ms | +5,5 ms | +14,0 ms | +105,2 ms |

Com c = 1, o acesso direto demora entre 3,2 e 10,9 ms. Todos os IC95% da sobrecarga média excluem zero. A sobrecarga cresce de forma aproximadamente linear com n: de 1 000 para 10 000 registos multiplica-se por 7,5 a 8,7.

![Latência p50 e p95](../benchmarks/results/fig_latency.png)

### Concorrência e recursos

- Com 10 000 registos e c = 50, a latência média via middleware chega a 8,6 s (administrador), 12,0 s (analista) e 5,6 s (público), contra 0,75 a 0,77 s no acesso direto.
- Com n = 10 000, o middleware serve 4,0 a 9,0 pedidos/s; o acesso direto, 63 a 103.
- A partir de c = 10 com n ≥ 1 000, o processo do middleware usa 96 % a 99 % de um núcleo: está saturado.
- A memória (RSS) fica entre 69 e 75 MB com n ≤ 100 e sobe até picos de 280 MB (administrador e analista) e 485 MB (público) com n = 10 000 e c = 50.
- Com n ≤ 100 e c = 50, a sobrecarga relativa é de apenas 9 % a 13 %, porque o acesso direto já demora cerca de 0,5 s; o limite está no backend ou no gerador de carga.
- Com n = 10 e c = 10, a diferença no p95 não é significativa (os intervalos incluem zero).

Tabelas completas em [`benchmarks/results/tables.md`](../benchmarks/results/tables.md).

### Interpretação: custo vs. ganho

O administrador mostra o custo puro da mediação: não ganha nada em payload nem em H(X), mas paga 4 a 172 ms por pedido, porque o middleware valida o token, recebe, interpreta e volta a serializar a resposta completa. O analista é o perfil mais caro (até 240 ms com c = 1), o que é compatível com as transformações campo a campo, como a pseudonimização HMAC; o ganho é moderado (cerca de 22 % dos bytes e 39 % da H(X)). O público tem o melhor compromisso: a agregação é mais barata do que manter todos os registos e elimina quase todo o payload.

Como cliente e servidores estavam na mesma máquina, a redução de bytes não se traduz em ganho de latência. Numa ligação de 100 Mbit/s (cerca de 12,5 MB/s), ∆D com n = 10 000 corresponderia a uma poupança estimada de 186 ms de transmissão no público e 42 ms no analista. É uma estimativa que ignora a latência de rede, o TCP e a compressão.

Até 100 registos, o custo (5 a 7 ms com c = 1) é aceitável face ao ganho de privacidade. Com 1 000 ou mais registos, o middleware num só processo torna-se o gargalo. Paginação, vários processos (*workers*) ou um parser JSON mais rápido são vias a testar.

## Limitações

- Cliente, backend e middleware partilharam a mesma máquina e competiram pelo CPU.
- As repetições correram sobre o mesmo processo do middleware para cada volume, sem reinício entre repetições.
- O custo do cálculo de H(X) dentro do middleware não foi medido (`METRICAS_ENTROPIA=0`).
- A variante restrita (`RISCO_ATIVO=1`) não foi medida.
- H(X) é a soma das entropias por atributo: ignora correlações e não mede o risco de reidentificação.

## Reproduzir

Ver [`benchmarks/README.md`](../benchmarks/README.md). Os scripts foram preparados com apoio de IA.
