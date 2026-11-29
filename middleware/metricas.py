"""Registo estruturado e métricas de redução de dados (Fase 3, tarefa 13).

Mede ``S_orig``, ``S_trans``, ``∆D`` (%) e latência por pedido,
registando apenas metadados operacionais (sem dados pessoais nos logs).
"""

from collections import deque
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import logging
from typing import Any

logger = logging.getLogger("middleware.metricas")


@dataclass(frozen=True, slots=True)
class RegistoMetrica:
    """Métricas de um pedido processado pelo middleware (sem PII)."""

    timestamp: str
    perfil: str
    recurso: str
    caminho: str
    status_code: int
    latencia_ms: float
    s_orig: int
    s_trans: int
    delta_d: float


def tamanho_json_bytes(dados: Any) -> int:
    """Calcula o tamanho em bytes da representação JSON UTF-8 compacta."""
    if dados is None:
        return 0
    return len(
        json.dumps(dados, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def calcular_delta_d(s_orig: int, s_trans: int) -> float:
    """Calcula a redução percentual de payload: ``∆D = (S_orig - S_trans) / S_orig * 100``."""
    if s_orig <= 0:
        return 0.0
    return round(((s_orig - s_trans) / s_orig) * 100, 2)


class ColetorMetricas:
    """Armazena métricas recentes em memória e emite logs estruturados sem PII."""

    def __init__(self, maximo: int = 1000) -> None:
        self._registos: deque[RegistoMetrica] = deque(maxlen=maximo)

    def registar(
        self,
        *,
        perfil: str,
        recurso: str,
        caminho: str,
        status_code: int,
        latencia_ms: float,
        s_orig: int,
        s_trans: int,
    ) -> RegistoMetrica:
        entrada = RegistoMetrica(
            timestamp=datetime.now(timezone.utc).isoformat(),
            perfil=perfil,
            recurso=recurso,
            caminho=caminho,
            status_code=status_code,
            latencia_ms=round(latencia_ms, 3),
            s_orig=s_orig,
            s_trans=s_trans,
            delta_d=calcular_delta_d(s_orig, s_trans),
        )
        self._registos.append(entrada)
        logger.info(json.dumps(asdict(entrada), ensure_ascii=False))
        return entrada

    def listar(self) -> list[dict[str, Any]]:
        """Devolve todos os registos armazenados (do mais antigo ao mais recente)."""
        return [asdict(r) for r in self._registos]

    def resumo(self) -> dict[str, Any]:
        """Devolve estatísticas agregadas por perfil."""
        por_perfil: dict[str, list[RegistoMetrica]] = {}
        for r in self._registos:
            por_perfil.setdefault(r.perfil, []).append(r)

        estatisticas: dict[str, Any] = {}
        for perfil, itens in por_perfil.items():
            n = len(itens)
            estatisticas[perfil] = {
                "pedidos": n,
                "latencia_media_ms": round(sum(i.latencia_ms for i in itens) / n, 3),
                "s_orig_medio": round(sum(i.s_orig for i in itens) / n, 1),
                "s_trans_medio": round(sum(i.s_trans for i in itens) / n, 1),
                "delta_d_medio": round(sum(i.delta_d for i in itens) / n, 2),
            }

        return {
            "total_pedidos": len(self._registos),
            "por_perfil": estatisticas,
        }
