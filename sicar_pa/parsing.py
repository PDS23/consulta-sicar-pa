"""Helpers puros de normalização e extração segura de dicionários aninhados."""

import unicodedata
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo


def safe_dict(val: Any) -> dict:
    return val if isinstance(val, dict) else {}


def g(d: Any, key: str, default: Any = None) -> Any:
    if isinstance(d, dict):
        val = d.get(key)
        return val if val is not None else default
    return default


def normalizar_cpf_cnpj(val_bruto: Any) -> str | None:
    """Remove pontuação e zero-preenche para 11 (CPF) ou 14 (CNPJ) dígitos."""
    if not val_bruto:
        return None
    digitos = "".join(c for c in str(val_bruto).strip() if c.isdigit())
    n = len(digitos)
    if 1 <= n <= 11:
        return digitos.zfill(11)
    if 12 <= n <= 14:
        return digitos.zfill(14)
    return None


def numero_br(val: Any) -> float | None:
    """Converte número vindo da API ('20,2720267989699' ou 20.27) em float; None se não der."""
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val)
    texto = str(val).strip().replace(" ", "")
    if not texto:
        return None
    if "," in texto:  # vírgula decimal; ponto, se houver, é separador de milhar
        texto = texto.replace(".", "").replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return None


def chave_nome(texto: Any) -> str:
    """Nome comparável: sem acento, minúsculo e com espaços normalizados."""
    sem_acento = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode()
    return " ".join(sem_acento.lower().split())


_BRASILIA = ZoneInfo("America/Sao_Paulo")


def data_brasilia(val: Any) -> str | None:
    """Data/hora em horário de Brasília ('dd/mm/aaaa HH:MM') a partir de um instante em UTC.

    Aceita ISO com 'Z' ('2026-01-15T22:41:38.649Z') ou sem fuso ('2026-01-15 22:41:38.649'),
    que é lido como UTC — é o que a API e o WMS (via `text/plain`) entregam.
    """
    if not val:
        return None
    texto = str(val).strip().replace("Z", "+00:00").replace(" ", "T", 1)
    try:
        dt = datetime.fromisoformat(texto)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_BRASILIA).strftime("%d/%m/%Y %H:%M")
