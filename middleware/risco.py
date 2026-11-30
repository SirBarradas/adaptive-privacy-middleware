"""Função de risco do contexto R(t) (Fase 4, tarefa 15).

Concretiza R(t) do Capítulo 4 da Parte 1 como uma soma ponderada de fatores
binários observáveis no pedido:

    R(t) = w_origem * f_origem + w_horario * f_horario + w_finalidade * f_finalidade

- ``f_origem = 1`` se o IP de origem não pertence a uma rede de confiança
  (ou não é um IP válido);
- ``f_horario = 1`` se o pedido chega fora do horário de funcionamento;
- ``f_finalidade = 1`` se o cabeçalho ``X-Finalidade`` está ausente ou não é
  uma das finalidades declaradas.

Com pesos não negativos e de soma <= 1, R(t) ∈ [0, 1]. Quando R(t) ultrapassa
o limiar θ, o middleware aplica a variante ``restrita`` da política do perfil.
O risco só pode tornar a política mais restritiva: um cliente que declare uma
finalidade falsa nunca recebe mais do que a política normal do seu perfil.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
import ipaddress
from typing import Any

CABECALHO_FINALIDADE = "X-Finalidade"
FATORES = ("origem", "horario", "finalidade")

RedeIP = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True, slots=True)
class ConfigRisco:
    """Parâmetros de R(t), lidos da secção ``risco`` de ``politicas.yaml``."""

    limiar: float
    pesos: Mapping[str, float]
    redes_confianca: tuple[RedeIP, ...]
    hora_inicio: int
    hora_fim: int
    finalidades: frozenset[str]


def _numero(valor: Any, nome: str) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        raise ValueError(f"'{nome}' tem de ser numérico.")
    return float(valor)


def config_risco_de_dict(raw: Any) -> ConfigRisco:
    """Valida a secção ``risco``; ``ValueError`` se inválida."""
    if not isinstance(raw, dict):
        raise ValueError("Secção 'risco' inválida.")

    limiar = _numero(raw.get("limiar"), "limiar")
    if not 0.0 <= limiar < 1.0:
        raise ValueError("'limiar' tem de estar em [0, 1).")

    pesos_raw = raw.get("pesos")
    if not isinstance(pesos_raw, dict) or set(pesos_raw) != set(FATORES):
        raise ValueError(f"'pesos' tem de definir exatamente {FATORES}.")
    pesos = {f: _numero(pesos_raw[f], f"pesos.{f}") for f in FATORES}
    if any(p < 0 for p in pesos.values()) or sum(pesos.values()) > 1.0 + 1e-9:
        raise ValueError("Pesos têm de ser >= 0 e somar no máximo 1.")

    redes_raw = raw.get("redes_confianca")
    if not isinstance(redes_raw, list) or not all(isinstance(r, str) for r in redes_raw):
        raise ValueError("'redes_confianca' tem de ser uma lista de redes (CIDR).")
    try:
        redes = tuple(ipaddress.ip_network(r, strict=True) for r in redes_raw)
    except ValueError as exc:
        raise ValueError("Rede de confiança inválida.") from exc

    horario = raw.get("horario")
    if not isinstance(horario, dict):
        raise ValueError("'horario' tem de definir 'inicio' e 'fim'.")
    inicio, fim = horario.get("inicio"), horario.get("fim")
    if (
        not isinstance(inicio, int) or isinstance(inicio, bool)
        or not isinstance(fim, int) or isinstance(fim, bool)
        or not 0 <= inicio < fim <= 24
    ):
        raise ValueError("'horario' inválido: requer 0 <= inicio < fim <= 24.")

    finalidades = raw.get("finalidades")
    if (
        not isinstance(finalidades, list) or not finalidades
        or not all(isinstance(f, str) and f.strip() for f in finalidades)
    ):
        raise ValueError("'finalidades' tem de ser uma lista não vazia de textos.")

    return ConfigRisco(
        limiar=limiar,
        pesos=pesos,
        redes_confianca=redes,
        hora_inicio=inicio,
        hora_fim=fim,
        finalidades=frozenset(f.strip() for f in finalidades),
    )


def fator_origem(ip: str | None, config: ConfigRisco) -> int:
    """1 se a origem não é um IP de uma rede de confiança."""
    if not ip:
        return 1
    try:
        endereco = ipaddress.ip_address(ip)
    except ValueError:
        return 1
    return 0 if any(endereco in rede for rede in config.redes_confianca) else 1


def fator_horario(instante: datetime, config: ConfigRisco) -> int:
    """1 se o pedido chega fora de [hora_inicio, hora_fim)."""
    return 0 if config.hora_inicio <= instante.hour < config.hora_fim else 1


def fator_finalidade(finalidade: str | None, config: ConfigRisco) -> int:
    """1 se a finalidade declarada está ausente ou não é reconhecida."""
    if finalidade is None:
        return 1
    return 0 if finalidade.strip() in config.finalidades else 1


def calcular_risco(
    ip: str | None,
    instante: datetime,
    finalidade: str | None,
    config: ConfigRisco,
) -> float:
    """R(t) ∈ [0, 1] para o contexto do pedido."""
    fatores = {
        "origem": fator_origem(ip, config),
        "horario": fator_horario(instante, config),
        "finalidade": fator_finalidade(finalidade, config),
    }
    return round(sum(config.pesos[f] * v for f, v in fatores.items()), 4)


def risco_elevado(risco: float, config: ConfigRisco) -> bool:
    """Decisão adaptativa: ``True`` quando R(t) > θ."""
    return risco > config.limiar
