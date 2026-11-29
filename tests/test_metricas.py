"""Testes de registo e métricas de privacidade (Fase 3, tarefa 13)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from middleware.app import criar_app as criar_middleware_app
from middleware.metricas import ColetorMetricas, calcular_delta_d, tamanho_json_bytes
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32
CHAVE_PSEUDONIMO = "chave-pseudonimo-de-teste-" + "c" * 32


def _cliente_com_metricas(
    n_registos: int = 10,
) -> tuple[TestClient, ColetorMetricas]:
    coletor = ColetorMetricas()
    backend = criar_backend_app(n=n_registos, chave=CHAVE_BACKEND)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        pseudonim_key=CHAVE_PSEUDONIMO,
        transport=httpx.ASGITransport(app=backend),
        coletor_metricas=coletor,
    )
    return TestClient(app), coletor


def test_tamanho_json_bytes():
    assert tamanho_json_bytes(None) == 0
    assert tamanho_json_bytes({"a": 1}) > 0
    assert tamanho_json_bytes([1, 2, 3]) > 0
    # Verifica que acentos são contados como UTF-8
    assert tamanho_json_bytes({"nome": "João"}) > len('{"nome":"Joao"}')


def test_calcular_delta_d():
    assert calcular_delta_d(1000, 400) == 60.0
    assert calcular_delta_d(1000, 1000) == 0.0
    assert calcular_delta_d(0, 0) == 0.0
    assert calcular_delta_d(100, 0) == 100.0


def test_coletor_registar_e_listar():
    coletor = ColetorMetricas(maximo=5)
    r = coletor.registar(
        perfil="analista", recurso="clientes", caminho="/clientes",
        status_code=200, latencia_ms=12.345, s_orig=5000, s_trans=2000,
    )
    assert r.delta_d == 60.0
    assert r.perfil == "analista"
    assert len(coletor.listar()) == 1

    # Respeita o máximo
    for i in range(10):
        coletor.registar(
            perfil="admin", recurso="clientes", caminho="/clientes",
            status_code=200, latencia_ms=1.0, s_orig=100, s_trans=50,
        )
    assert len(coletor.listar()) == 5


def test_coletor_resumo_por_perfil():
    coletor = ColetorMetricas()
    for _ in range(3):
        coletor.registar(
            perfil="administrador", recurso="clientes", caminho="/clientes",
            status_code=200, latencia_ms=10.0, s_orig=1000, s_trans=1000,
        )
    for _ in range(2):
        coletor.registar(
            perfil="analista", recurso="clientes", caminho="/clientes",
            status_code=200, latencia_ms=20.0, s_orig=1000, s_trans=400,
        )

    resumo = coletor.resumo()
    assert resumo["total_pedidos"] == 5
    assert resumo["por_perfil"]["administrador"]["pedidos"] == 3
    assert resumo["por_perfil"]["administrador"]["delta_d_medio"] == 0.0
    assert resumo["por_perfil"]["analista"]["pedidos"] == 2
    assert resumo["por_perfil"]["analista"]["delta_d_medio"] == 60.0


def test_pedido_regista_metricas_com_s_orig_e_s_trans():
    http, coletor = _cliente_com_metricas(n_registos=10)
    token_admin = gerar_token("administrador", SEGREDO)
    token_analista = gerar_token("analista", SEGREDO)

    http.get("/clientes", headers={"Authorization": f"Bearer {token_admin}"})
    http.get("/clientes", headers={"Authorization": f"Bearer {token_analista}"})

    registos = coletor.listar()
    assert len(registos) == 2

    # Admin: s_orig == s_trans (manter tudo, exceto campos novos)
    admin = registos[0]
    assert admin["perfil"] == "administrador"
    assert admin["s_orig"] > 0
    assert admin["s_trans"] > 0
    assert admin["delta_d"] >= 0.0
    assert admin["latencia_ms"] > 0

    # Analista: s_trans < s_orig (omissões + mascaramento reduzem)
    analista = registos[1]
    assert analista["perfil"] == "analista"
    assert analista["s_trans"] < analista["s_orig"]
    assert analista["delta_d"] > 0


def test_metricas_nao_contem_dados_pessoais():
    http, coletor = _cliente_com_metricas(n_registos=5)
    token = gerar_token("administrador", SEGREDO)
    http.get("/clientes/1", headers={"Authorization": f"Bearer {token}"})

    registos = coletor.listar()
    texto = str(registos)
    # Nenhum campo pessoal pode aparecer nas métricas
    for campo in ("nome", "email", "nif", "morada", "exemplo.pt"):
        assert campo not in texto.lower()


def test_endpoint_metricas_so_para_administrador():
    http, coletor = _cliente_com_metricas(n_registos=5)

    # Sem token → 401
    r_sem = http.get("/metricas")
    assert r_sem.status_code == 401

    # Analista → 403
    tok_analista = gerar_token("analista", SEGREDO)
    r_analista = http.get("/metricas", headers={"Authorization": f"Bearer {tok_analista}"})
    assert r_analista.status_code == 403

    # Admin → 200
    tok_admin = gerar_token("administrador", SEGREDO)
    # Primeiro faz pedidos para gerar métricas
    http.get("/clientes", headers={"Authorization": f"Bearer {tok_admin}"})
    http.get("/clientes", headers={"Authorization": f"Bearer {tok_analista}"})
    r_metricas = http.get("/metricas", headers={"Authorization": f"Bearer {tok_admin}"})
    assert r_metricas.status_code == 200
    dados = r_metricas.json()
    assert "resumo" in dados and "registos" in dados
    assert dados["resumo"]["total_pedidos"] >= 2
    assert "administrador" in dados["resumo"]["por_perfil"]


def test_erros_tambem_registam_metricas():
    http, coletor = _cliente_com_metricas(n_registos=5)

    # 401 (sem token)
    http.get("/clientes")
    # 404
    tok = gerar_token("administrador", SEGREDO)
    http.get("/clientes/999999", headers={"Authorization": f"Bearer {tok}"})

    registos = coletor.listar()
    assert any(r["status_code"] == 401 for r in registos)
    assert any(r["status_code"] == 404 for r in registos)
