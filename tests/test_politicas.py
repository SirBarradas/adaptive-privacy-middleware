"""Testes do motor de políticas de privacidade (Fase 3, tarefa 10)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app import criar_app as criar_backend_app
from middleware.app import criar_app as criar_middleware_app
from middleware.politicas import ErroPolitica, MotorPoliticas, carregar_politicas
from scripts.gerar_token import gerar_token

SEGREDO = "segredo-jwt-de-teste-" + "a" * 32
CHAVE_BACKEND = "chave-backend-de-teste-" + "b" * 32


class _TransporteComContador(httpx.ASGITransport):
    def __init__(self, app):
        super().__init__(app=app)
        self.pedidos = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.pedidos += 1
        return await super().handle_async_request(request)


def test_carrega_politicas_por_defeito_e_seleciona_regras():
    motor = carregar_politicas()

    admin = motor.obter_politica("clientes", "administrador")
    assert admin.modo == "registos"
    assert admin.campos["nif"].acao == "manter"

    analista = motor.obter_politica("clientes", "analista")
    assert analista.modo == "registos"
    assert analista.campos["id"].acao == "pseudonimizar"
    assert analista.campos["email"].parametros == {
        "manter_inicio": 1,
        "manter_dominio": True,
    }

    publico = motor.obter_politica("clientes", "publico")
    assert publico.modo == "agregado"
    assert publico.k_min == 5
    assert len(publico.agregacoes) == 3


@pytest.mark.parametrize(
    "conteudo_yaml",
    [
        pytest.param("", id="vazio"),
        pytest.param(":::invalido", id="yaml_mal_formado"),
        pytest.param("recursos: {}", id="sem_versao"),
        pytest.param("versao: 1\nrecursos: {}", id="recursos_vazios"),
        pytest.param(
            "versao: 1\nrecursos:\n  clientes:\n    perfis:\n      a:\n        modo: desconhecido",
            id="modo_invalido",
        ),
        pytest.param(
            "versao: 1\nrecursos:\n  clientes:\n    perfis:\n      a:\n        modo: registos\n        campos:\n          id: { acao: apagar }",
            id="acao_invalida",
        ),
        pytest.param(
            "versao: 1\nrecursos:\n  clientes:\n    perfis:\n      p:\n        modo: agregado\n        k_min: 0\n        agregacoes: []",
            id="k_min_invalido",
        ),
        pytest.param(
            "versao: 1\nrecursos:\n  clientes:\n    perfis:\n      p:\n        modo: agregado\n        k_min: 5\n        agregacoes:\n          - nome: m\n            funcao: media\n            agrupar_por: distrito",
            id="media_sem_campo",
        ),
    ],
)
def test_carregar_politicas_invalidas_falha_fechado(tmp_path, conteudo_yaml):
    ficheiro = tmp_path / "politicas.yaml"
    ficheiro.write_text(conteudo_yaml, encoding="utf-8")

    with pytest.raises(ErroPolitica):
        carregar_politicas(ficheiro)


def test_carregar_politicas_inexistente_falha_fechado(tmp_path):
    with pytest.raises(ErroPolitica):
        carregar_politicas(tmp_path / "nao_existe.yaml")


def test_obter_politica_recurso_ou_perfil_desconhecido_falha_fechado():
    motor = carregar_politicas()

    with pytest.raises(ErroPolitica):
        motor.obter_politica("encomendas", "administrador")

    with pytest.raises(ErroPolitica):
        motor.obter_politica("clientes", "convidado")


def test_omite_campos_nao_previstos_e_campos_omitir():
    motor = carregar_politicas()
    registo = {
        "id": 1,
        "nome": "Ana Silva",
        "email": "ana@exemplo.pt",
        "nif": "123456789",
        "concelho": "Lisboa",
        "distrito": "Lisboa",
        "saldo": 100.0,
        "campo_novo_backend": "segredo-interno",
    }

    admin_filtrado = motor.aplicar("clientes", "administrador", registo)
    assert "campo_novo_backend" not in admin_filtrado
    assert admin_filtrado["nome"] == "Ana Silva"

    analista_filtrado = motor.aplicar("clientes", "analista", registo)
    assert "campo_novo_backend" not in analista_filtrado
    assert "nome" not in analista_filtrado
    assert "email" not in analista_filtrado  # sem transformador, não vaza raw
    assert analista_filtrado == {
        "concelho": "Lisboa",
        "distrito": "Lisboa",
        "saldo": 100.0,
    }


def test_aplicar_com_transformador_e_erro_fail_closed():
    motor = carregar_politicas()
    registo = {"id": 1, "nome": "Ana", "email": "ana@exemplo.pt", "saldo": 50.0}

    resultado = motor.aplicar(
        "clientes",
        "analista",
        registo,
        transformar=lambda campo, valor, regra: f"{regra.acao}:{valor}",
    )
    assert resultado == {
        "id": "pseudonimizar:1",
        "email": "mascarar:ana@exemplo.pt",
        "saldo": 50.0,
    }

    def falhar(_campo, _valor, _regra):
        raise RuntimeError("erro interno")

    with pytest.raises(ErroPolitica):
        motor.aplicar("clientes", "analista", registo, transformar=falhar)


def test_app_nao_arranca_com_politicas_invalidas(tmp_path):
    ficheiro = tmp_path / "politicas.yaml"
    ficheiro.write_text("versao: invalida", encoding="utf-8")

    with pytest.raises(ErroPolitica):
        criar_middleware_app(
            jwt_secret=SEGREDO,
            backend_key=CHAVE_BACKEND,
            politicas_path=ficheiro,
        )


def test_app_recusa_perfil_sem_politica_sem_contactar_backend():
    backend = criar_backend_app(n=5, chave=CHAVE_BACKEND)
    transporte = _TransporteComContador(backend)
    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        perfis_validos=["administrador", "auditor"],
        transport=transporte,
    )
    http = TestClient(app)
    # Token válido com perfil "auditor" que não existe em policies/politicas.yaml
    import jwt
    from datetime import datetime, timedelta, timezone

    agora = datetime.now(timezone.utc)
    token = jwt.encode(
        {
            "iss": "apm-idp-teste",
            "aud": "adaptive-privacy-middleware",
            "sub": "auditor01",
            "perfil": "auditor",
            "iat": agora,
            "exp": agora + timedelta(minutes=10),
        },
        SEGREDO,
        algorithm="HS256",
    )

    resposta = http.get("/clientes", headers={"Authorization": f"Bearer {token}"})
    assert resposta.status_code == 403
    assert resposta.json() == {"erro": "Proibido"}
    assert transporte.pedidos == 0


def test_app_omite_campos_novos_e_falha_fechado_se_payload_invalido():
    async def responder_com_campo_novo(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"id": 1, "nome": "Ana", "campo_extra": "nao-expor"},
        )

    app = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        transport=httpx.MockTransport(responder_com_campo_novo),
    )
    http = TestClient(app)
    token = gerar_token("administrador", SEGREDO)

    resposta = http.get("/clientes/1", headers={"Authorization": f"Bearer {token}"})
    assert resposta.status_code == 200
    assert resposta.json() == {"id": 1, "nome": "Ana"}
    assert "campo_extra" not in resposta.text

    async def responder_formato_invalido(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json="texto-inesperado")

    app_invalido = criar_middleware_app(
        jwt_secret=SEGREDO,
        backend_key=CHAVE_BACKEND,
        transport=httpx.MockTransport(responder_formato_invalido),
    )
    http_invalido = TestClient(app_invalido)
    recusa = http_invalido.get(
        "/clientes/1", headers={"Authorization": f"Bearer {token}"}
    )
    assert recusa.status_code == 403
    assert "texto-inesperado" not in recusa.text
