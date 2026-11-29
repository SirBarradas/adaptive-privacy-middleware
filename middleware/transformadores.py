"""Transformadores de privacidade (Fase 3, tarefa 11).

Implementa as transformações previstas nas políticas:
``manter``, ``omitir``, ``mascarar``, ``generalizar``, ``pseudonimizar``
(HMAC-SHA256 com chave externa) e ``agregar`` (respeitando ``k_min``).
"""

from collections import defaultdict
from datetime import date
import hashlib
import hmac
from typing import Any

from middleware.politicas import (
    AgregadorDados,
    ErroPolitica,
    PoliticaPerfil,
    RegraAgregacao,
    RegraCampo,
    TransformadorCampo,
)


def manter(valor: Any) -> Any:
    """Devolve o valor original sem alterações."""
    return valor


def omitir(_valor: Any) -> None:
    """Omite o valor (devolve ``None``)."""
    return None


def mascarar(
    valor: Any,
    manter_inicio: int = 0,
    manter_fim: int = 0,
    manter_dominio: bool = False,
    caractere: str = "*",
) -> Any:
    """Mascara parcialmente um valor textual (ex.: email ou NIF)."""
    if valor is None:
        return None

    texto = str(valor)
    if manter_inicio < 0 or manter_fim < 0:
        raise ErroPolitica("Parâmetros de mascaramento negativos são inválidos.")

    if manter_dominio and "@" in texto:
        local, dominio = texto.split("@", 1)
        visivel_inicio = local[:manter_inicio] if manter_inicio else ""
        n_mascarados = max(len(local) - len(visivel_inicio), 3)
        return f"{visivel_inicio}{caractere * n_mascarados}@{dominio}"

    if not texto:
        return ""

    if len(texto) <= manter_inicio + manter_fim:
        return caractere * max(len(texto), 3)

    inicio = texto[:manter_inicio] if manter_inicio else ""
    fim = texto[-manter_fim:] if manter_fim else ""
    n_mascarados = len(texto) - len(inicio) - len(fim)
    return f"{inicio}{caractere * n_mascarados}{fim}"


def generalizar(valor: Any, nivel: str) -> Any:
    """Reduz a granularidade de um valor conforme ``nivel`` (``ano`` ou ``cp4``)."""
    if valor is None:
        return None

    texto = str(valor).strip()
    if nivel == "ano":
        try:
            return str(date.fromisoformat(texto).year)
        except ValueError as exc:
            raise ErroPolitica("Valor inválido para generalização por 'ano'.") from exc

    if nivel == "cp4":
        prefixo = texto.split("-", 1)[0]
        if len(prefixo) != 4 or not prefixo.isdigit():
            raise ErroPolitica("Valor inválido para generalização por 'cp4'.")
        return prefixo

    raise ErroPolitica(f"Nível de generalização desconhecido: '{nivel}'.")


def pseudonimizar(valor: Any, chave: str, tamanho: int = 16) -> str | None:
    """Gera pseudónimo determinístico via HMAC-SHA256 com chave externa."""
    if valor is None:
        return None
    if not chave:
        raise ErroPolitica("PSEUDONIM_KEY não definida para pseudonimização.")

    resumo = hmac.new(
        chave.encode("utf-8"),
        str(valor).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return resumo[:tamanho]


def _calcular_idade(data_iso: str, referencia: date) -> int:
    try:
        nasc = date.fromisoformat(data_iso)
    except ValueError as exc:
        raise ErroPolitica("Data de nascimento inválida para agregação.") from exc
    fez_anos = (referencia.month, referencia.day) >= (nasc.month, nasc.day)
    return referencia.year - nasc.year - (0 if fez_anos else 1)


def _faixa_etaria(idade: int, faixas: tuple[str, ...]) -> str | None:
    for faixa in faixas:
        if faixa.endswith("+") and faixa[:-1].isdigit():
            if idade >= int(faixa[:-1]):
                return faixa
        elif "-" in faixa:
            partes = faixa.split("-", 1)
            if partes[0].isdigit() and partes[1].isdigit():
                if int(partes[0]) <= idade <= int(partes[1]):
                    return faixa
    return None


def _chave_agrupamento(
    registo: dict[str, Any],
    regra: RegraAgregacao,
    data_referencia: date,
) -> str | None:
    bruto = registo.get(regra.agrupar_por)
    if bruto is None:
        return None
    if regra.faixas_etarias:
        idade = _calcular_idade(str(bruto), data_referencia)
        return _faixa_etaria(idade, regra.faixas_etarias)
    return str(bruto)


def agregar_registos(
    registos: list[dict[str, Any]],
    politica: PoliticaPerfil,
    data_referencia: date | None = None,
) -> dict[str, dict[str, int | float]]:
    """Calcula agregações respeitando o limiar mínimo ``k_min`` por grupo."""
    if politica.modo != "agregado" or politica.k_min is None:
        raise ErroPolitica("Política inválida para agregação.")

    referencia = data_referencia or date.today()
    k_min = politica.k_min
    saida: dict[str, dict[str, int | float]] = {}

    for regra in politica.agregacoes:
        grupos: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for registo in registos:
            if not isinstance(registo, dict):
                raise ErroPolitica("Registo inválido na agregação.")
            chave = _chave_agrupamento(registo, regra, referencia)
            if chave is not None:
                grupos[chave].append(registo)

        resultado_regra: dict[str, int | float] = {}
        for chave, itens in grupos.items():
            if len(itens) < k_min:
                continue

            if regra.funcao == "contagem":
                resultado_regra[chave] = len(itens)
            elif regra.funcao == "media":
                assert regra.campo is not None
                valores = [
                    float(item[regra.campo])
                    for item in itens
                    if item.get(regra.campo) is not None
                ]
                if len(valores) >= k_min:
                    resultado_regra[chave] = round(sum(valores) / len(valores), 2)

        saida[regra.nome] = resultado_regra

    return saida


def criar_transformador(pseudonim_key: str) -> TransformadorCampo:
    """Devolve função de transformação de campos ligada à ``PSEUDONIM_KEY``."""

    def _transformar(_campo: str, valor: Any, regra: RegraCampo) -> Any:
        acao = regra.acao
        params = regra.parametros
        if acao == "manter":
            return manter(valor)
        if acao == "omitir":
            return omitir(valor)
        if acao == "mascarar":
            return mascarar(
                valor,
                manter_inicio=int(params.get("manter_inicio", 0)),
                manter_fim=int(params.get("manter_fim", 0)),
                manter_dominio=bool(params.get("manter_dominio", False)),
            )
        if acao == "generalizar":
            nivel = params.get("nivel")
            if not isinstance(nivel, str):
                raise ErroPolitica("Parâmetro 'nivel' ausente em generalização.")
            return generalizar(valor, nivel)
        if acao == "pseudonimizar":
            return pseudonimizar(valor, pseudonim_key)

        raise ErroPolitica(f"Ação desconhecida: '{acao}'.")

    return _transformar


def criar_agregador(data_referencia: date | None = None) -> AgregadorDados:
    """Devolve função de agregação compatível com ``MotorPoliticas.aplicar``."""

    def _agregar(registos: list[dict[str, Any]], politica: PoliticaPerfil) -> Any:
        return agregar_registos(registos, politica, data_referencia=data_referencia)

    return _agregar
