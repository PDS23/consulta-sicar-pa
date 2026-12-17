"""Bloco do Streamlit para o complemento WMS (sem token), usado pela Consulta Rápida.

Fica fora do `app.py` para ele continuar um ponto de entrada fino. O resultado de cada
consulta é guardado em `st.session_state.wms_cache`: clicar em qualquer outro botão
dispara um rerun do Streamlit, e sem o cache a tela perderia o que acabou de ser buscado.
"""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
import streamlit as st

from .parsing import data_brasilia
from .wms import (
    AVISO_STATUS,
    AVISO_USO,
    ImovelWms,
    comparar_com_api,
    comparar_titularidade,
    consultar_imovel_wms,
    normalizar_codigo_car,
)

_ICONE_RESULTADO = {"igual": "✅ igual", "diferente": "⚠️ diferente", "ausente no WMS": "➖ ausente no WMS"}


def _status_difere(api: Any, wms: str | None) -> bool:
    return bool(api and wms) and str(api).strip().lower() != str(wms).strip().lower()


def _tabela_temas(imovel: ImovelWms, reg_api: dict[str, Any] | None) -> pd.DataFrame:
    if reg_api and reg_api.get("areas_camadas"):
        linhas = comparar_com_api(imovel, reg_api["areas_camadas"])
        return pd.DataFrame(
            {
                "Tema": [l["tema"] for l in linhas],
                "API (ha)": [l["api_ha"] for l in linhas],
                "WMS (ha)": [l["wms_ha"] for l in linhas],
                "Resultado": [_ICONE_RESULTADO.get(l["resultado"], l["resultado"]) for l in linhas],
            }
        )
    return pd.DataFrame(
        {
            "Tema": [t.rotulo for t in imovel.temas.values()],
            "WMS (ha)": [t.area_ha for t in imovel.temas.values()],
            "Situação": [{"ok": "✅ ok", "vazio": "➖ sem feição", "erro": "❌ erro do servidor"}[t.status] for t in imovel.temas.values()],
        }
    )


def renderizar_wms(codigo_car: Any, reg_api: dict[str, Any] | None = None, chave: str = "", auto: bool = False) -> None:
    """Mostra (e, sob demanda, busca) o complemento WMS de um imóvel.

    `reg_api` é o registro da busca autenticada, quando existe: habilita a comparação
    lado a lado de áreas, situação e titular. `auto=True` busca assim que o bloco aparece
    (modo "só WMS"); sem isso a busca espera o clique, para não martelar o servidor.
    """
    cache = st.session_state.setdefault("wms_cache", {})
    codigo = normalizar_codigo_car(codigo_car)
    st.markdown("#### 🛰️ Complemento: WMS do SICAR-PA (sem token)")
    if codigo is None:
        st.error("Código do CAR inválido para o WMS. Formato esperado: `PA-1500107-` seguido de 32 caracteres.")
        return

    clicou = st.button("Consultar WMS", key=f"wms_btn_{chave}")
    if clicou or (auto and codigo not in cache):
        with st.spinner("Consultando o WMS do SICAR-PA (3 a 10 s)..."):
            cache[codigo] = consultar_imovel_wms(codigo)
    imovel: ImovelWms | None = cache.get(codigo)
    if imovel is None:
        st.caption("Busca titular(es), datas e áreas por tema direto no serviço público, sem usar o token.")
        return
    if not imovel.encontrado:
        st.warning(" ".join(imovel.avisos) or "Imóvel não encontrado no WMS.")
        return

    st.caption(AVISO_USO)

    c1, c2, c3 = st.columns(3)
    c1.write(f"**Situação (WMS):** {imovel.situacao or 'N/A'}")
    c2.write(f"**Protocolo em:** {data_brasilia(imovel.data_criacao) or 'N/A'}")
    c3.write(f"**Tipo:** {imovel.tipo or 'N/A'} · **Município:** {imovel.municipio or 'N/A'}")
    if reg_api and _status_difere(reg_api.get("statusCAR"), imovel.situacao):
        st.warning(
            f"A API informa **{reg_api.get('statusCAR')}** e o WMS informa **{imovel.situacao}**. "
            "O WMS costuma estar defasado nas suspensões; vale a informação da API."
        )

    if imovel.titulares:
        st.markdown("**Titular(es) — dado pessoal**")
        st.dataframe(
            pd.DataFrame([{"Nome": t.nome, "CPF/CNPJ": t.documento} for t in imovel.titulares]),
            hide_index=True,
            use_container_width=True,
        )
        if reg_api and reg_api.get("proprietarios"):
            conf = comparar_titularidade(imovel, reg_api["proprietarios"])
            st.caption(f"Conferência com a API — nomes: **{conf['nomes']}**, documentos: **{conf['documentos']}**.")

    st.markdown("**Áreas por tema**")
    st.dataframe(_tabela_temas(imovel, reg_api), hide_index=True, use_container_width=True)
    for tema in imovel.temas.values():
        if tema.status != "ok":
            st.caption(f"{tema.rotulo}: {tema.aviso}")

    colecao = imovel.to_feature_collection()
    if colecao["features"]:
        st.download_button(
            "🗺️ Baixar geometrias (GeoJSON, sem dados pessoais)",
            json.dumps(colecao, ensure_ascii=False).encode("utf-8"),
            file_name=f"{imovel.codigo_car}_wms.geojson",
            mime="application/geo+json",
            key=f"wms_dl_{chave}",
        )
    for aviso in imovel.avisos:
        if aviso != AVISO_STATUS:
            st.caption(f"ℹ️ {aviso}")
