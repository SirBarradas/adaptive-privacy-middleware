"""Testes da utilidade U e da validação das variantes restritas (Fase 4, tarefa 16)."""

import copy

import pytest
import yaml

from middleware.politicas import (
    CAMINHO_POLITICAS_POR_DEFEITO,
    ErroPolitica,
    carregar_politicas,
)
from middleware.utilidade import (
    PESOS_POR_DEFEITO,
    calcular_utilidade,
    cumpre_minimo,
    validar_pesos,
)


@pytest.fixture
def base() -> dict:
    return yaml.safe_load(CAMINHO_POLITICAS_POR_DEFEITO.read_text(encoding="utf-8"))


def _carregar(tmp_path, dados: dict):
    caminho = tmp_path / "politicas.yaml"
    caminho.write_text(yaml.safe_dump(dados, allow_unicode=True), encoding="utf-8")
    return carregar_politicas(caminho)


def _perfil(dados: dict, perfil: str) -> dict:
    return dados["recursos"]["clientes"]["perfis"][perfil]


# --- Funções de utilidade -----------------------------------------------------------

def test_calcular_utilidade():
    assert calcular_utilidade(["manter"] * 4, PESOS_POR_DEFEITO) == 1.0
    assert calcular_utilidade(["omitir"] * 4, PESOS_POR_DEFEITO) == 0.0
    assert calcular_utilidade(["manter", "omitir"], PESOS_POR_DEFEITO) == 0.5
    assert calcular_utilidade(["mascarar", "generalizar"], PESOS_POR_DEFEITO) == 0.375
    assert calcular_utilidade([], PESOS_POR_DEFEITO) == 0.0


def test_cumpre_minimo_com_tolerancia():
    assert cumpre_minimo(0.1 + 0.2, 0.3)
    assert cumpre_minimo(0.5, 0.3)
    assert not cumpre_minimo(0.29, 0.3)


def test_validar_pesos():
    assert validar_pesos(None) == PESOS_POR_DEFEITO
    assert validar_pesos({"mascarar": 0.4})["mascarar"] == 0.4
    for invalido in (
        {"cifrar": 0.5}, {"mascarar": 1.5}, {"mascarar": "alto"}, {"mascarar": True},
        {"manter": 0.9}, {"omitir": 0.1}, ["manter"],
    ):
        with pytest.raises(ValueError):
            validar_pesos(invalido)


def test_utilidades_da_politica_por_defeito():
    motor = carregar_politicas()
    assert motor.utilidade("clientes", "administrador") == 1.0
    assert motor.utilidade("clientes", "administrador", restrita=True) == 0.65
    assert motor.utilidade("clientes", "analista") == 0.5
    assert motor.utilidade("clientes", "analista", restrita=True) == 0.3
    assert motor.utilidade("clientes", "publico") is None
    assert motor.obter_politica("clientes", "publico", restrita=True).k_min == 10


def test_variante_restrita_inexistente_falha_fechado(tmp_path, base):
    del base["risco"]
    del _perfil(base, "analista")["restrita"]
    motor = _carregar(tmp_path, base)
    with pytest.raises(ErroPolitica):
        motor.obter_politica("clientes", "analista", restrita=True)


# --- Validação das variantes (fail-closed no arranque) ----------------------------

def _mutar(base: dict, funcao) -> dict:
    dados = copy.deepcopy(base)
    funcao(dados)
    return dados


CASOS_INVALIDOS = {
    "u_abaixo_do_minimo": lambda d: _perfil(d, "analista").update(u_min=0.35),
    "u_min_fora_de_0_1": lambda d: _perfil(d, "analista").update(u_min=1.5),
    "u_min_nao_numerico": lambda d: _perfil(d, "analista").update(u_min="alto"),
    "normal_abaixo_do_minimo": lambda d: _perfil(d, "administrador").update(u_min=1.0)
        or _perfil(d, "administrador")["campos"].update(morada={"acao": "omitir"}),
    "restrita_sem_u_min": lambda d: _perfil(d, "administrador").pop("u_min"),
    "restrita_expoe_campo_novo": lambda d: _perfil(d, "analista")["restrita"]["campos"]
        .update(telefone={"acao": "omitir"}),
    "restrita_menos_restritiva": lambda d: _perfil(d, "analista")["restrita"]["campos"]
        .update(email={"acao": "manter"}),
    "restrita_mesmo_peso_outra_acao": lambda d: _perfil(d, "analista")["restrita"]["campos"]
        .update(id={"acao": "generalizar", "nivel": "ano"}),
    "restrita_outro_modo": lambda d: _perfil(d, "publico").update(
        restrita={"modo": "registos", "campos": {"distrito": {"acao": "manter"}}}
    ),
    "restrita_aninhada": lambda d: _perfil(d, "analista")["restrita"].update(
        restrita={"modo": "registos", "campos": {"id": {"acao": "omitir"}}}
    ),
    "restrita_mal_formada": lambda d: _perfil(d, "analista").update(restrita="sim"),
    "risco_sem_restrita": lambda d: _perfil(d, "analista").pop("restrita"),
    "agregado_k_min_menor": lambda d: _perfil(d, "publico")["restrita"].update(k_min=3),
    "agregado_nova_agregacao": lambda d: _perfil(d, "publico")["restrita"].update(
        agregacoes=[{"nome": "clientes_por_concelho", "funcao": "contagem",
                     "agrupar_por": "concelho"}]
    ),
    "utilidade_mal_formada": lambda d: d.update(utilidade=["manter"]),
    "pesos_invalidos": lambda d: d.update(utilidade={"pesos": {"mascarar": 2}}),
}


@pytest.mark.parametrize("caso", sorted(CASOS_INVALIDOS))
def test_variante_invalida_impede_arranque(tmp_path, base, caso):
    with pytest.raises(ErroPolitica):
        _carregar(tmp_path, _mutar(base, CASOS_INVALIDOS[caso]))


def test_pesos_configurados_alteram_utilidade(tmp_path, base):
    base["utilidade"]["pesos"]["mascarar"] = 0.5
    motor = _carregar(tmp_path, base)
    # Analista normal: id .5, email .5, nif .5, data .5, cp .5, concelho 1, distrito 1, saldo 1
    assert motor.utilidade("clientes", "analista") == 0.55


def test_politica_sem_seccoes_da_fase4_continua_valida(tmp_path, base):
    del base["risco"]
    del base["utilidade"]
    for perfil in ("administrador", "analista", "publico"):
        _perfil(base, perfil).pop("restrita")
        _perfil(base, perfil).pop("u_min", None)
    motor = _carregar(tmp_path, base)
    assert motor.config_risco is None
    assert motor.utilidade("clientes", "analista") == 0.5
