"""Testes da função de risco R(t) e da decisão adaptativa (Fase 4, tarefa 15)."""

from datetime import datetime
import json
import logging

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from backend.dados import gerar_clientes
from middleware.app import criar_app as criar_middleware_app
from middleware.metricas import ColetorMetricas
from middleware.politicas import carregar_politicas
from middleware.risco import (
    config_risco_de_dict,
    calcular_risco,
    fator_finalidade,
    fator_horario,
    fator_origem,
    risco_elevado,
)
from middleware.transformadores import (
    agregar_registos,
    generalizar,
    mascarar,
    pseudonimizar,
)
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32

IP_CONFIANCA = "127.0.0.1"
IP_EXTERNO = "203.0.113.7"          # TEST-NET-3 (RFC 5737)
DIA = datetime(2026, 11, 30, 10, 0)
NOITE = datetime(2026, 11, 30, 23, 30)

CONFIG = config_risco_de_dict({
    "limiar": 0.5,
    "pesos": {"origem": 0.4, "horario": 0.3, "finalidade": 0.3},
    "redes_confianca": ["127.0.0.0/8", "::1/128", "10.0.0.0/8"],
    "horario": {"inicio": 8, "fim": 20},
    "finalidades": ["gestao_clientes", "auditoria"],
})


# --- Fatores e R(t) ---------------------------------------------------------------

@pytest.mark.parametrize("ip, esperado", [
    ("127.0.0.1", 0), ("10.20.30.40", 0), ("::1", 0),
    ("203.0.113.7", 1), ("2001:db8::1", 1), ("testclient", 1), ("", 1), (None, 1),
])
def test_fator_origem(ip, esperado):
    assert fator_origem(ip, CONFIG) == esperado


@pytest.mark.parametrize("hora, esperado", [(7, 1), (8, 0), (12, 0), (19, 0), (20, 1), (0, 1)])
def test_fator_horario(hora, esperado):
    assert fator_horario(datetime(2026, 1, 1, hora, 59), CONFIG) == esperado


@pytest.mark.parametrize("finalidade, esperado", [
    ("gestao_clientes", 0), (" auditoria ", 0), (None, 1), ("", 1), ("marketing", 1),
    ("GESTAO_CLIENTES", 1),
])
def test_fator_finalidade(finalidade, esperado):
    assert fator_finalidade(finalidade, CONFIG) == esperado


@pytest.mark.parametrize("ip, instante, finalidade, risco, elevado", [
    (IP_CONFIANCA, DIA, "auditoria", 0.0, False),
    (IP_CONFIANCA, DIA, None, 0.3, False),
    (IP_EXTERNO, DIA, "auditoria", 0.4, False),
    (IP_CONFIANCA, NOITE, None, 0.6, True),
    (IP_EXTERNO, DIA, None, 0.7, True),
    (IP_EXTERNO, NOITE, "auditoria", 0.7, True),
    (IP_EXTERNO, NOITE, None, 1.0, True),
])
def test_calcular_risco_e_limiar(ip, instante, finalidade, risco, elevado):
    r = calcular_risco(ip, instante, finalidade, CONFIG)
    assert r == pytest.approx(risco)
    assert 0.0 <= r <= 1.0
    assert risco_elevado(r, CONFIG) is elevado


def test_limiar_e_estritamente_maior():
    config = config_risco_de_dict({
        "limiar": 0.4,
        "pesos": {"origem": 0.4, "horario": 0.3, "finalidade": 0.3},
        "redes_confianca": [], "horario": {"inicio": 8, "fim": 20},
        "finalidades": ["auditoria"],
    })
    assert risco_elevado(calcular_risco(IP_EXTERNO, DIA, "auditoria", config), config) is False


@pytest.mark.parametrize("alteracao", [
    {"limiar": 1.0},
    {"limiar": "alto"},
    {"pesos": {"origem": 0.5, "horario": 0.5, "finalidade": 0.5}},
    {"pesos": {"origem": -0.1, "horario": 0.5, "finalidade": 0.5}},
    {"pesos": {"origem": 0.5, "horario": 0.5}},
    {"redes_confianca": ["10.0.0.1/8"]},
    {"redes_confianca": "127.0.0.0/8"},
    {"horario": {"inicio": 20, "fim": 8}},
    {"horario": {"inicio": 0, "fim": 25}},
    {"finalidades": []},
])
def test_config_risco_invalida(alteracao):
    base = {
        "limiar": 0.5,
        "pesos": {"origem": 0.4, "horario": 0.3, "finalidade": 0.3},
        "redes_confianca": ["127.0.0.0/8"],
        "horario": {"inicio": 8, "fim": 20},
        "finalidades": ["auditoria"],
    }
    with pytest.raises(ValueError):
        config_risco_de_dict({**base, **alteracao})


def test_politica_com_risco_invalido_falha_fechado(tmp_path):
    from middleware.politicas import CAMINHO_POLITICAS_POR_DEFEITO, ErroPolitica

    dados = yaml.safe_load(CAMINHO_POLITICAS_POR_DEFEITO.read_text(encoding="utf-8"))
    dados["risco"]["limiar"] = 2
    caminho = tmp_path / "politicas.yaml"
    caminho.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
    with pytest.raises(ErroPolitica):
        carregar_politicas(caminho)


# --- Integração na API ------------------------------------------------------------

def _cliente(
    ip: str,
    instante: datetime,
    coletor: ColetorMetricas | None = None,
    risco_ativo: bool | None = True,
    n_registos: int = 60,
) -> TestClient:
    backend = criar_backend_app(n=n_registos, chave=CHAVE_BACKEND)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.ASGITransport(app=backend),
        coletor_metricas=coletor,
        risco_ativo=risco_ativo,
        relogio=lambda: instante,
    )
    return TestClient(app, client=(ip, 50000))


def _cabecalhos(perfil: str, finalidade: str | None = None) -> dict[str, str]:
    cab = {"Authorization": f"Bearer {gerar_token(perfil, SEGREDO)}"}
    if finalidade is not None:
        cab["X-Finalidade"] = finalidade
    return cab


def test_risco_baixo_aplica_politica_normal():
    http = _cliente(IP_CONFIANCA, DIA)
    original = gerar_clientes(1)[0]
    admin = http.get("/clientes/1", headers=_cabecalhos("administrador", "auditoria"))
    assert admin.json() == original
    analista = http.get("/clientes/1", headers=_cabecalhos("analista", "analise_estatistica"))
    assert set(analista.json()) == {
        "id", "email", "nif", "data_nasc", "codigo_postal", "concelho", "distrito", "saldo",
    }


def test_risco_elevado_aplica_variante_restrita_administrador():
    http = _cliente(IP_EXTERNO, DIA)  # origem externa + sem finalidade -> R = 0.7
    c = gerar_clientes(1)[0]
    resposta = http.get("/clientes/1", headers=_cabecalhos("administrador"))
    assert resposta.status_code == 200
    assert resposta.json() == {
        "id": c["id"],
        "nome": c["nome"],
        "email": mascarar(c["email"], manter_inicio=1, manter_dominio=True),
        "nif": mascarar(c["nif"], manter_fim=4),
        "data_nasc": generalizar(c["data_nasc"], "ano"),
        "codigo_postal": generalizar(c["codigo_postal"], "cp4"),
        "concelho": c["concelho"],
        "distrito": c["distrito"],
        "saldo": c["saldo"],
    }


def test_risco_elevado_aplica_variante_restrita_analista():
    http = _cliente(IP_CONFIANCA, NOITE)  # noite + sem finalidade -> R = 0.6
    originais = gerar_clientes(60)
    resposta = http.get("/clientes", headers=_cabecalhos("analista"))
    assert resposta.status_code == 200
    assert resposta.json() == [
        {
            "id": pseudonimizar(c["id"], CHAVE_PSEUDONIMO),
            "data_nasc": generalizar(c["data_nasc"], "ano"),
            "distrito": c["distrito"],
            "saldo": c["saldo"],
        }
        for c in originais
    ]


def test_risco_elevado_aplica_variante_restrita_publico():
    http = _cliente(IP_EXTERNO, NOITE, n_registos=60)
    originais = gerar_clientes(60)
    resposta = http.get("/clientes", headers=_cabecalhos("publico", "auditoria"))
    assert resposta.status_code == 200

    motor = carregar_politicas()
    restrita = motor.obter_politica("clientes", "publico", restrita=True)
    normal = motor.obter_politica("clientes", "publico")
    assert resposta.json() == agregar_registos(originais, restrita)
    assert all(v >= 10 for v in resposta.json()["clientes_por_distrito"].values())
    # Com k_min = 10 há menos grupos divulgados do que com k_min = 5.
    assert len(resposta.json()["clientes_por_distrito"]) < len(
        agregar_registos(originais, normal)["clientes_por_distrito"]
    )


def test_finalidade_declarada_nao_da_mais_do_que_a_politica_normal():
    # Mesmo com contexto de risco zero, o analista nunca recebe nome ou morada.
    http = _cliente(IP_CONFIANCA, DIA)
    resposta = http.get("/clientes/1", headers=_cabecalhos("analista", "auditoria"))
    assert "nome" not in resposta.json() and "morada" not in resposta.json()


def test_risco_desligado_mantem_comportamento_da_fase3(monkeypatch):
    monkeypatch.delenv("RISCO_ATIVO", raising=False)
    coletor = ColetorMetricas()
    http = _cliente(IP_EXTERNO, NOITE, coletor=coletor, risco_ativo=None)
    resposta = http.get("/clientes/1", headers=_cabecalhos("administrador"))
    assert resposta.json() == gerar_clientes(1)[0]
    registo = coletor.listar()[0]
    assert registo["risco"] is None and registo["variante"] == "normal"


def test_risco_ativo_por_variavel_de_ambiente(monkeypatch):
    monkeypatch.setenv("RISCO_ATIVO", "1")
    coletor = ColetorMetricas()
    http = _cliente(IP_EXTERNO, NOITE, coletor=coletor, risco_ativo=None)
    resposta = http.get("/clientes/1", headers=_cabecalhos("administrador"))
    assert "morada" not in resposta.json()
    assert coletor.listar()[0]["variante"] == "restrita"


def test_risco_ativo_sem_seccao_risco_nao_arranca(tmp_path):
    from middleware.politicas import CAMINHO_POLITICAS_POR_DEFEITO

    dados = yaml.safe_load(CAMINHO_POLITICAS_POR_DEFEITO.read_text(encoding="utf-8"))
    del dados["risco"]
    caminho = tmp_path / "politicas.yaml"
    caminho.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")

    with pytest.raises(RuntimeError):
        criar_middleware_app(
            jwt_secret=SEGREDO, backend_key=CHAVE_BACKEND,
            politicas_path=caminho, risco_ativo=True,
        )
    # Sem risco ativo, a mesma política arranca normalmente.
    criar_middleware_app(
        jwt_secret=SEGREDO, backend_key=CHAVE_BACKEND,
        politicas_path=caminho, risco_ativo=False,
    )


def test_metricas_registam_risco_variante_e_utilidade_sem_ip(caplog):
    coletor = ColetorMetricas()
    http = _cliente(IP_EXTERNO, NOITE, coletor=coletor)
    with caplog.at_level(logging.INFO, logger="middleware.metricas"):
        http.get("/clientes", headers=_cabecalhos("administrador"))
        http.get("/clientes", headers=_cabecalhos("analista", "auditoria"))
        http.get("/clientes", headers=_cabecalhos("publico"))

    admin, analista, publico = coletor.listar()
    assert admin["risco"] == 1.0 and admin["variante"] == "restrita"
    assert admin["utilidade"] == 0.65
    assert analista["risco"] == 0.7 and analista["utilidade"] == 0.3
    assert publico["variante"] == "restrita" and publico["utilidade"] is None
    assert coletor.resumo()["por_perfil"]["administrador"]["pedidos_restritos"] == 1

    texto = "\n".join(r.getMessage() for r in caplog.records)
    assert IP_EXTERNO not in texto
    assert all("ip" not in json.loads(r.getMessage()) for r in caplog.records)
