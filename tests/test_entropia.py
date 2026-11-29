"""Testes da entropia de Shannon H(X) (Fase 4, tarefa 14)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from backend.dados import gerar_clientes
from middleware.app import criar_app as criar_middleware_app
from middleware.entropia import (
    entropia,
    entropia_por_atributo,
    entropia_resposta,
    entropia_total,
)
from middleware.metricas import ColetorMetricas
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32


def test_entropia_valores_conhecidos():
    assert entropia(["a", "b", "c", "d"]) == 2.0          # uniforme em 4 -> 2 bits
    assert entropia(["x"] * 10) == 0.0                     # constante -> 0
    assert entropia([]) == 0.0
    assert entropia([0, 1]) == 1.0
    assert entropia(["a", "a", "a", "b"]) == pytest.approx(0.8113, abs=1e-4)


def test_entropia_ignora_none_e_aceita_valores_compostos():
    assert entropia(["a", None, "b", None]) == 1.0
    assert entropia([None, None]) == 0.0
    assert entropia([{"x": 1}, {"x": 1}, [1, 2]]) == pytest.approx(0.9183, abs=1e-4)


def test_entropia_nunca_negativa():
    assert str(entropia(["só"])) == "0.0"


def test_entropia_por_atributo_e_total():
    registos = [
        {"distrito": "Lisboa", "saldo": 1},
        {"distrito": "Porto", "saldo": 1},
        {"distrito": "Lisboa", "saldo": 1, "extra": "x"},
        {"distrito": "Porto", "saldo": 1},
    ]
    assert entropia_por_atributo(registos) == {"distrito": 1.0, "saldo": 0.0, "extra": 0.0}
    assert entropia_total(registos) == 1.0


def test_entropia_total_de_um_registo_ou_agregado():
    assert entropia_total({"id": 1}) is None
    assert entropia_total([]) == 0.0
    assert entropia_resposta({"clientes_por_distrito": {"Lisboa": 5}}, agregado=True) == 0.0
    assert entropia_resposta([{"a": 1}, {"a": 2}], agregado=False) == 1.0


def test_transformacoes_do_analista_reduzem_entropia():
    from middleware.politicas import carregar_politicas
    from middleware.transformadores import criar_transformador

    originais = gerar_clientes(200)
    motor = carregar_politicas()
    transformados = motor.aplicar(
        "clientes", "analista", originais, transformar=criar_transformador(CHAVE_PSEUDONIMO)
    )
    h_orig = entropia_por_atributo(originais)
    h_trans = entropia_por_atributo(transformados)

    # Pseudonimização mantém a entropia do id (continua único por cliente).
    assert h_trans["id"] == h_orig["id"]
    # Generalização reduz a granularidade e, com ela, a informação exposta.
    assert h_trans["data_nasc"] < h_orig["data_nasc"]
    assert h_trans["codigo_postal"] < h_orig["codigo_postal"]
    # Campos omitidos deixam de existir.
    assert "nome" not in h_trans and "morada" not in h_trans
    assert entropia_total(transformados) < entropia_total(originais)


def _cliente(coletor: ColetorMetricas, calcular_entropia: bool | None = None) -> TestClient:
    backend = criar_backend_app(n=40, chave=CHAVE_BACKEND)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.ASGITransport(app=backend),
        coletor_metricas=coletor,
        calcular_entropia=calcular_entropia,
    )
    return TestClient(app)


def _pedir(http: TestClient, perfil: str, caminho: str = "/clientes") -> None:
    http.get(caminho, headers={"Authorization": f"Bearer {gerar_token(perfil, SEGREDO)}"})


def test_metricas_registam_entropia_por_perfil():
    coletor = ColetorMetricas()
    http = _cliente(coletor)
    for perfil in ("administrador", "analista", "publico"):
        _pedir(http, perfil)
    _pedir(http, "administrador", "/clientes/1")

    admin, analista, publico, item = coletor.listar()
    assert admin["h_orig"] > 0 and admin["h_trans"] == admin["h_orig"]
    assert analista["h_orig"] == admin["h_orig"]
    assert 0 < analista["h_trans"] < analista["h_orig"]
    assert publico["h_orig"] == admin["h_orig"] and publico["h_trans"] == 0.0
    assert item["h_orig"] is None and item["h_trans"] is None

    resumo = coletor.resumo()["por_perfil"]
    assert resumo["analista"]["h_trans_medio"] == analista["h_trans"]


def test_entropia_desligavel(monkeypatch):
    coletor = ColetorMetricas()
    _pedir(_cliente(coletor, calcular_entropia=False), "analista")
    assert coletor.listar()[0]["h_orig"] is None

    monkeypatch.setenv("METRICAS_ENTROPIA", "0")
    coletor_env = ColetorMetricas()
    _pedir(_cliente(coletor_env), "analista")
    assert coletor_env.listar()[0]["h_trans"] is None
    assert coletor_env.resumo()["por_perfil"]["analista"]["h_trans_medio"] is None
