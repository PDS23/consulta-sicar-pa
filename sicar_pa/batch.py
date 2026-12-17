"""Processamento em lote: roda a mesma busca individual por linha de planilha."""

from typing import Any, Callable

import pandas as pd
import time

from .client import buscar_sicar_completo
from .config import BLOCOS_CAMPOS, CAMPOS_WMS, TEMAS_WMS
from .wms import consultar_imovel_wms, normalizar_codigo_car

ProgressCallback = Callable[[int, int, str], None]


def _campos_wms(codigo: Any, campos_selecionados: list[str]) -> dict[str, Any]:
    """Consulta o WMS (sem token) para um CAR e devolve os campos `wms_*`; nunca levanta."""
    temas = [k for k in TEMAS_WMS if f"wms_area_{k}" in campos_selecionados]
    try:
        return consultar_imovel_wms(codigo, temas=temas, incluir_geometria=False).registro_plano()
    except Exception as e:  # um imóvel com problema não pode derrubar o lote inteiro
        return {**{c: "ERRO WMS" for c in CAMPOS_WMS}, "wms_observacao": f"erro inesperado: {e}"[:200]}


def processar_lote_planilha(
    df_input: pd.DataFrame,
    coluna_busca: str,
    var_payload: str,
    campos_selecionados: list[str],
    token: str,
    url: str,
    progress_callback: ProgressCallback | None = None,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    df_resultado = df_input.copy()
    mapa_chaves_nomes = {k: v for b in BLOCOS_CAMPOS.values() for k, v in b.items()}
    cols_add = [mapa_chaves_nomes[c] for c in campos_selecionados if c in mapa_chaves_nomes]
    for c in cols_add:
        df_resultado[c] = None

    novas_linhas: list[dict[str, Any]] = []
    todos_brutos: list[dict[str, Any]] = []
    total = len(df_input)
    precisa_wms = any(c in CAMPOS_WMS for c in campos_selecionados)
    # Sem token, só dá para consultar por código do CAR, e só pelo WMS.
    so_wms = precisa_wms and not (token or "").strip() and var_payload == "codigoCar"

    for idx, row in df_input.iterrows():
        valor_pesquisa = row.get(coluna_busca)
        if progress_callback:
            progress_callback(idx + 1, total, str(valor_pesquisa))

        if pd.isna(valor_pesquisa) or str(valor_pesquisa).strip() == "":
            l = row.to_dict()
            l.update({c: "VAZIO" for c in cols_add})
            novas_linhas.append(l)
            continue

        if so_wms:
            codigo = normalizar_codigo_car(valor_pesquisa)
            regs = [{"codigoCAR": codigo}] if codigo else []
        else:
            regs = buscar_sicar_completo(var_payload, valor_pesquisa, token, url)
        if regs and precisa_wms:
            for reg in regs:
                reg.update(_campos_wms(reg.get("codigoCAR"), campos_selecionados))

        if not regs:
            l = row.to_dict()
            l.update({c: "NAO ENCONTRADO" for c in cols_add})
            novas_linhas.append(l)
        else:
            if not so_wms:  # downloads de shapefile/PDF precisam dos ids da API
                todos_brutos.extend(regs)
            for reg in regs:
                l = row.to_dict()
                for c_raw in campos_selecionados:
                    if c_raw in mapa_chaves_nomes:
                        l[mapa_chaves_nomes[c_raw]] = reg.get(c_raw, "N/A")
                novas_linhas.append(l)
        time.sleep(0.3)

    return pd.DataFrame(novas_linhas), todos_brutos
