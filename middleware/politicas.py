"""Motor de políticas de privacidade (Fase 3, tarefa 10).

Carrega e valida o ficheiro de políticas YAML, seleciona as regras por
``(recurso, perfil)``, omite por defeito campos não previstos e aplica
*fail-closed* perante qualquer erro ou ausência de política.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any

import yaml

CAMINHO_POLITICAS_POR_DEFEITO = (
    Path(__file__).resolve().parent.parent / "policies" / "politicas.yaml"
)

ACOES_VALIDAS = frozenset(
    {"manter", "omitir", "mascarar", "pseudonimizar", "generalizar"}
)
MODOS_VALIDOS = frozenset({"registos", "agregado"})
FUNCOES_AGREGACAO_VALIDAS = frozenset({"contagem", "media"})


class ErroPolitica(Exception):
    """Política ausente, mal formada ou impossível de aplicar (fail-closed)."""


@dataclass(frozen=True, slots=True)
class RegraCampo:
    """Regra de transformação para um campo individual."""

    acao: str
    parametros: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RegraAgregacao:
    """Definição de uma agregação para perfis em modo ``agregado``."""

    nome: str
    funcao: str
    agrupar_por: str
    campo: str | None = None
    faixas_etarias: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PoliticaPerfil:
    """Política aplicável a um par ``(recurso, perfil)``."""

    modo: str
    campos: dict[str, RegraCampo] = field(default_factory=dict)
    k_min: int | None = None
    agregacoes: tuple[RegraAgregacao, ...] = ()


TransformadorCampo = Callable[[str, Any, RegraCampo], Any]
AgregadorDados = Callable[[list[dict[str, Any]], PoliticaPerfil], Any]


def _validar_campos(campos_raw: Any, contexto: str) -> dict[str, RegraCampo]:
    if not isinstance(campos_raw, dict) or not campos_raw:
        raise ErroPolitica(f"Secção 'campos' inválida em {contexto}.")

    campos: dict[str, RegraCampo] = {}
    for nome_campo, regra_raw in campos_raw.items():
        if not isinstance(nome_campo, str) or not nome_campo.strip():
            raise ErroPolitica(f"Nome de campo inválido em {contexto}.")
        if not isinstance(regra_raw, dict):
            raise ErroPolitica(f"Regra inválida para '{nome_campo}' em {contexto}.")

        acao = regra_raw.get("acao")
        if not isinstance(acao, str) or acao not in ACOES_VALIDAS:
            raise ErroPolitica(
                f"Ação inválida '{acao}' para '{nome_campo}' em {contexto}."
            )

        parametros = {k: v for k, v in regra_raw.items() if k != "acao"}
        campos[nome_campo] = RegraCampo(acao=acao, parametros=parametros)

    return campos


def _validar_agregacoes(
    agregacoes_raw: Any, contexto: str
) -> tuple[RegraAgregacao, ...]:
    if not isinstance(agregacoes_raw, list) or not agregacoes_raw:
        raise ErroPolitica(f"Secção 'agregacoes' inválida em {contexto}.")

    regras: list[RegraAgregacao] = []
    for item in agregacoes_raw:
        if not isinstance(item, dict):
            raise ErroPolitica(f"Agregação inválida em {contexto}.")

        nome = item.get("nome")
        funcao = item.get("funcao")
        agrupar_por = item.get("agrupar_por")
        campo = item.get("campo")
        faixas = item.get("faixas_etarias", ())

        if not isinstance(nome, str) or not nome.strip():
            raise ErroPolitica(f"Nome de agregação inválido em {contexto}.")
        if not isinstance(funcao, str) or funcao not in FUNCOES_AGREGACAO_VALIDAS:
            raise ErroPolitica(f"Função '{funcao}' inválida em {contexto}.")
        if not isinstance(agrupar_por, str) or not agrupar_por.strip():
            raise ErroPolitica(f"Campo 'agrupar_por' inválido em {contexto}.")
        if funcao == "media" and (not isinstance(campo, str) or not campo.strip()):
            raise ErroPolitica(f"Agregação '{nome}' requer 'campo' em {contexto}.")
        if not isinstance(faixas, (list, tuple)) or not all(
            isinstance(f, str) for f in faixas
        ):
            raise ErroPolitica(f"Faixas etárias inválidas em '{nome}' ({contexto}).")

        regras.append(
            RegraAgregacao(
                nome=nome,
                funcao=funcao,
                agrupar_por=agrupar_por,
                campo=campo,
                faixas_etarias=tuple(faixas),
            )
        )

    return tuple(regras)


def _validar_politica_perfil(
    perfil_raw: Any, recurso: str, perfil: str
) -> PoliticaPerfil:
    contexto = f"({recurso}, {perfil})"
    if not isinstance(perfil_raw, dict):
        raise ErroPolitica(f"Política inválida em {contexto}.")

    modo = perfil_raw.get("modo")
    if not isinstance(modo, str) or modo not in MODOS_VALIDOS:
        raise ErroPolitica(f"Modo inválido '{modo}' em {contexto}.")

    if modo == "registos":
        campos = _validar_campos(perfil_raw.get("campos"), contexto)
        return PoliticaPerfil(modo="registos", campos=campos)

    k_min = perfil_raw.get("k_min")
    if not isinstance(k_min, int) or isinstance(k_min, bool) or k_min < 1:
        raise ErroPolitica(f"'k_min' inválido em {contexto}.")

    agregacoes = _validar_agregacoes(perfil_raw.get("agregacoes"), contexto)
    return PoliticaPerfil(modo="agregado", k_min=k_min, agregacoes=agregacoes)


class MotorPoliticas:
    """Seleciona e aplica políticas de privacidade por ``(recurso, perfil)``."""

    def __init__(self, politicas: dict[tuple[str, str], PoliticaPerfil]) -> None:
        if not politicas:
            raise ErroPolitica("Nenhuma política carregada.")
        self._politicas = dict(politicas)

    def obter_politica(self, recurso: str, perfil: str) -> PoliticaPerfil:
        """Devolve a política para ``(recurso, perfil)`` ou falha fechada."""
        politica = self._politicas.get((recurso, perfil))
        if politica is None:
            raise ErroPolitica(
                f"Sem política definida para o recurso '{recurso}' e perfil '{perfil}'."
            )
        return politica

    def filtrar_registo(
        self,
        registo: Any,
        politica: PoliticaPerfil,
        transformar: TransformadorCampo | None = None,
    ) -> dict[str, Any]:
        """Aplica regras de campos a um registo, omitindo campos não previstos."""
        if politica.modo != "registos":
            raise ErroPolitica("filtrar_registo requer política em modo 'registos'.")
        if not isinstance(registo, dict):
            raise ErroPolitica("Registo inválido: esperado um objeto JSON.")

        resultado: dict[str, Any] = {}
        for campo, valor in registo.items():
            regra = politica.campos.get(campo)
            if regra is None or regra.acao == "omitir":
                continue
            if regra.acao == "manter":
                resultado[campo] = valor
                continue
            if transformar is not None:
                try:
                    resultado[campo] = transformar(campo, valor, regra)
                except ErroPolitica:
                    raise
                except Exception as exc:
                    raise ErroPolitica(
                        f"Falha ao transformar o campo '{campo}'."
                    ) from exc
            # Sem transformador configurado (antes da tarefa 11), omite por segurança.

        return resultado

    def aplicar(
        self,
        recurso: str,
        perfil: str,
        dados: Any,
        transformar: TransformadorCampo | None = None,
        agregar: AgregadorDados | None = None,
    ) -> Any:
        """Aplica a política de ``(recurso, perfil)`` aos dados do backend."""
        politica = self.obter_politica(recurso, perfil)

        if politica.modo == "registos":
            if isinstance(dados, list):
                return [
                    self.filtrar_registo(item, politica, transformar) for item in dados
                ]
            if isinstance(dados, dict):
                return self.filtrar_registo(dados, politica, transformar)
            raise ErroPolitica("Formato de dados inválido para política de registos.")

        if not isinstance(dados, list):
            raise ErroPolitica("Política agregada requer uma lista de registos.")
        if agregar is None:
            raise ErroPolitica("Modo agregado requer um agregador configurado.")
        try:
            return agregar(dados, politica)
        except ErroPolitica:
            raise
        except Exception as exc:
            raise ErroPolitica("Falha ao calcular agregação.") from exc


def carregar_politicas(caminho: str | Path | None = None) -> MotorPoliticas:
    """Lê e valida um ficheiro YAML de políticas, fail-closed se inválido."""
    if caminho is None:
        env_caminho = os.environ.get("POLICIES_PATH")
        alvo = Path(env_caminho) if env_caminho else CAMINHO_POLITICAS_POR_DEFEITO
    else:
        alvo = Path(caminho)

    try:
        conteudo = alvo.read_text(encoding="utf-8")
    except OSError as exc:
        raise ErroPolitica(f"Não foi possível ler as políticas em '{alvo}'.") from exc

    try:
        dados = yaml.safe_load(conteudo)
    except yaml.YAMLError as exc:
        raise ErroPolitica("Ficheiro de políticas YAML inválido.") from exc

    if not isinstance(dados, dict):
        raise ErroPolitica("Estrutura raiz das políticas inválida.")

    versao = dados.get("versao")
    if not isinstance(versao, int) or isinstance(versao, bool) or versao < 1:
        raise ErroPolitica("Versão de políticas inválida ou ausente.")

    recursos_raw = dados.get("recursos")
    if not isinstance(recursos_raw, dict) or not recursos_raw:
        raise ErroPolitica("Secção 'recursos' ausente ou vazia.")

    politicas: dict[tuple[str, str], PoliticaPerfil] = {}
    for nome_recurso, bloco_recurso in recursos_raw.items():
        if not isinstance(nome_recurso, str) or not nome_recurso.strip():
            raise ErroPolitica("Nome de recurso inválido.")
        if not isinstance(bloco_recurso, dict):
            raise ErroPolitica(f"Bloco inválido para o recurso '{nome_recurso}'.")

        perfis_raw = bloco_recurso.get("perfis")
        if not isinstance(perfis_raw, dict) or not perfis_raw:
            raise ErroPolitica(f"Secção 'perfis' ausente em '{nome_recurso}'.")

        for nome_perfil, perfil_raw in perfis_raw.items():
            if not isinstance(nome_perfil, str) or not nome_perfil.strip():
                raise ErroPolitica(f"Nome de perfil inválido em '{nome_recurso}'.")
            politicas[(nome_recurso, nome_perfil)] = _validar_politica_perfil(
                perfil_raw, nome_recurso, nome_perfil
            )

    return MotorPoliticas(politicas)
