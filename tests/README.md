# tests

Testes funcionais e de segurança com `pytest`. Executar a partir da raiz do repositório:

```bash
pytest
```

Os testes dos scripts de benchmark (`test_benchmarks.py`) precisam das dependências extra e são ignorados se não estiverem instaladas:

```bash
pip install -r benchmarks/requirements-benchmark.txt
```
