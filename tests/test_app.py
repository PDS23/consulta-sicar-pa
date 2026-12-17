"""Testa o app Streamlit de ponta a ponta com AppTest (sem rede, sem navegador).

Cobre a regressão em que clicar no botão de download de shapefile disparava
um rerun que apagava os resultados da Consulta Rápida antes do download
acontecer, porque eles só existiam dentro do bloco `if st.button(...)`.
"""

from streamlit.testing.v1 import AppTest

REG_FAKE = {
    "codigoCAR": "PA-1500107-XXXX",
    "nome": "Fazenda Teste",
    "condicao": "Ativo",
    "area": 42.0,
    "carId": "car-123",
    "idDemonstrativo": "pdf-1",
    "idObjetoFormulario": "form-1",
    "nomeDemonstrativo": "Demonstrativo.pdf",
}

SHAPE_FAKE = {"nomeArquivo": "area_imovel.zip", "url": "https://example.org/shape.zip"}


def _app_com_busca_mockada(monkeypatch):
    monkeypatch.setattr("sicar_pa.client.buscar_sicar_completo", lambda *a, **k: [REG_FAKE])
    monkeypatch.setattr("sicar_pa.downloads.obter_urls_shapefile", lambda *a, **k: [SHAPE_FAKE])
    monkeypatch.setattr("sicar_pa.downloads.baixar_camada_shapefile", lambda *a, **k: b"fake-zip-bytes")
    monkeypatch.setattr("sicar_pa.downloads.baixar_demonstrativo_pdf", lambda *a, **k: b"fake-pdf-bytes")
    return AppTest.from_file("../app.py", default_timeout=15)


def test_consulta_rapida_exibe_resultado_apos_busca(monkeypatch):
    at = _app_com_busca_mockada(monkeypatch)
    at.run()
    at.button[0].click().run()  # botão "Consultar SICAR"

    assert not at.exception
    assert any("Fazenda Teste" in e.label for e in at.expander)


def test_resultados_sobrevivem_ao_clique_no_botao_de_download(monkeypatch):
    """Regressão: antes da correção, esse segundo clique apagava os resultados."""
    at = _app_com_busca_mockada(monkeypatch)
    at.run()
    at.button[0].click().run()  # busca

    assert any("Fazenda Teste" in e.label for e in at.expander)

    botao_shape = next(b for b in at.button if b.label == "📥 area_imovel.zip")
    botao_shape.click().run()

    assert not at.exception
    assert any("Fazenda Teste" in e.label for e in at.expander)
    assert any(db.label == "Salvar" for db in at.download_button)


def test_download_demonstrativo_pdf_na_consulta_rapida(monkeypatch):
    at = _app_com_busca_mockada(monkeypatch)
    at.run()
    at.button[0].click().run()  # busca

    assert any(b.label == "📄 Demonstrativo.pdf" for b in at.button)

    botao_pdf = next(b for b in at.button if b.label == "📄 Demonstrativo.pdf")
    botao_pdf.click().run()

    assert not at.exception
    assert any("Fazenda Teste" in e.label for e in at.expander)
    assert any(db.label == "Salvar" for db in at.download_button)


# ---------------------------------------------------------------- complemento WMS
CAR_VALIDO = "PA-1500107-0123456789ABCDEF0123456789ABCDEF"


def _imovel_wms_fake(codigo, **kwargs):
    from sicar_pa.wms import ImovelWms, TemaWms, Titular

    im = ImovelWms(
        codigo_car=codigo, encontrado=True, situacao="Ativo", tipo="IRU", municipio="Abaetetuba",
        data_criacao="2026-01-15T22:41:38.649Z", geometria={"type": "Polygon", "coordinates": []},
        titulares=[Titular("Titular Exemplo", "12345678909")],
    )
    im.temas = {
        "area_consolidada": TemaWms("area_consolidada", "Área Consolidada", "x", "ok", 20.27,
                                    feicoes=[{"geometry": {"type": "Polygon", "coordinates": []}, "properties": {"num_area": 20.27}}]),
        "vegetacao_nativa": TemaWms("vegetacao_nativa", "Remanescente de Vegetação Nativa", "x", "vazio", None,
                                    aviso="tema não publicado no WMS para este imóvel"),
    }
    return im


def _tabelas(at):
    return [d.value for d in at.dataframe]


def test_consulta_so_wms_sem_token_mostra_titular_e_temas(monkeypatch):
    monkeypatch.setattr("sicar_pa.wms_ui.consultar_imovel_wms", _imovel_wms_fake)
    at = AppTest.from_file("../app.py", default_timeout=15)
    at.run()
    next(t for t in at.text_input if t.label == "Valor:").set_value(CAR_VALIDO)
    next(b for b in at.button if b.label == "Consultar só no WMS (sem token)").click().run()

    assert not at.exception
    assert any("Complemento: WMS" in m.value for m in at.markdown)
    tabelas = _tabelas(at)
    assert any("Nome" in t.columns and "Titular Exemplo" in t["Nome"].tolist() for t in tabelas)
    temas = next(t for t in tabelas if "Tema" in t.columns)
    assert "API (ha)" not in temas.columns  # sem token não há com o que comparar
    assert any(db.label.startswith("🗺️ Baixar geometrias") for db in at.download_button)


def test_wms_so_aparece_para_busca_por_codigo_do_car(monkeypatch):
    at = AppTest.from_file("../app.py", default_timeout=15)
    at.run()
    assert any(b.label == "Consultar só no WMS (sem token)" for b in at.button)
    at.selectbox[0].select("CPF/CNPJ do Proprietario").run()
    assert not any(b.label == "Consultar só no WMS (sem token)" for b in at.button)


def test_codigo_invalido_no_modo_so_wms_mostra_erro(monkeypatch):
    at = AppTest.from_file("../app.py", default_timeout=15)
    at.run()
    next(t for t in at.text_input if t.label == "Valor:").set_value("x' OR '1'='1")
    next(b for b in at.button if b.label == "Consultar só no WMS (sem token)").click().run()
    assert not at.exception
    assert any("inválido" in e.value for e in at.error)


def test_wms_compara_com_a_api_e_avisa_quando_a_situacao_diverge(monkeypatch):
    reg = {
        **REG_FAKE, "codigoCAR": CAR_VALIDO, "statusCAR": "Suspenso",
        "areas_camadas": {"Área Consolidada": 20.27, "Remanescente de Vegetação Nativa": 9.0},
        "proprietarios": [{"nome": "TITULAR EXEMPLO", "documento": "12345678909", "tipo": "Proprietário"}],
    }
    monkeypatch.setattr("sicar_pa.client.buscar_sicar_completo", lambda *a, **k: [reg])
    monkeypatch.setattr("sicar_pa.downloads.obter_urls_shapefile", lambda *a, **k: [])
    monkeypatch.setattr("sicar_pa.wms_ui.consultar_imovel_wms", _imovel_wms_fake)
    at = AppTest.from_file("../app.py", default_timeout=15)
    at.run()
    at.button[0].click().run()  # Consultar SICAR
    next(b for b in at.button if b.label == "Consultar WMS").click().run()

    assert not at.exception
    assert any("Suspenso" in w.value and "Ativo" in w.value for w in at.warning)
    comparacao = next(t for t in _tabelas(at) if "API (ha)" in t.columns)
    resultados = dict(zip(comparacao["Tema"], comparacao["Resultado"]))
    assert resultados["Área Consolidada"] == "✅ igual"
    assert resultados["Remanescente de Vegetação Nativa"] == "➖ ausente no WMS"
    assert any("nomes: **igual**" in c.value for c in at.caption)
