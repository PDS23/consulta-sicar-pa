"""Testes do módulo WMS (sem rede: `requests.get` é simulado).

Todos os dados abaixo são inventados: código de CAR, nomes, CPFs e áreas.
"""

import json

import pandas as pd
import pytest

from sicar_pa import wms
from sicar_pa.batch import processar_lote_planilha
from sicar_pa.config import BLOCOS_CAMPOS, CAMPOS_WMS, TEMAS_WMS
from sicar_pa.wms import (
    AVISO_STATUS,
    ImovelWms,
    TemaWms,
    Titular,
    WmsErro,
    comparar_com_api,
    comparar_titularidade,
    consultar_imovel_wms,
    normalizar_codigo_car,
)

CAR = "PA-1500107-0123456789ABCDEF0123456789ABCDEF"
ID = 777
OUTRO_ID = 888

KML_IMOVEL = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><MultiGeometry>
<Point><coordinates>-52.380,-3.769</coordinates></Point>
<Polygon><outerBoundaryIs><LinearRing><coordinates>
-52.386,-3.771 -52.374,-3.771 -52.374,-3.767 -52.386,-3.767 -52.386,-3.771
</coordinates></LinearRing></outerBoundaryIs>
<innerBoundaryIs><LinearRing><coordinates>
-52.380,-3.770 -52.379,-3.770 -52.379,-3.769 -52.380,-3.770
</coordinates></LinearRing></innerBoundaryIs></Polygon>
</MultiGeometry></Placemark></Document></kml>"""

KML_VAZIO = '<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document></Document></kml>'

EXCECAO_SRID = (
    '<?xml version="1.0" encoding="UTF-8" standalone="no"?><!DOCTYPE ServiceExceptionReport SYSTEM '
    '"http://exemplo/WMS_exception_1_1_1.dtd"> <ServiceExceptionReport version="1.1.1"><ServiceException>\n'
    "java.io.IOException\nERRO: Operation on two geometries with different SRIDs\n"
    "</ServiceException></ServiceExceptionReport>"
)

POLIGONO = {"type": "MultiPolygon", "coordinates": [[[[-52.386, -3.771], [-52.374, -3.771], [-52.374, -3.767], [-52.386, -3.771]]]]}


def _feicao(props, geom=POLIGONO):
    return {"type": "Feature", "id": "x.fid-1", "geometry": geom, "properties": props}


def _json(*feicoes):
    return json.dumps({"type": "FeatureCollection", "features": list(feicoes)}).encode()


FICHA_TEXTO = f"""Results for FeatureType 'secar-pa:vw_imovel_geom_uni':
--------------------------------------------
id_imovel = {OUTRO_ID}
codigo = PA-1500107-FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF
protocolo = PA-1500107-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
area_ha = 5000.1
situacao = PE
tipo = AST
nome = Vizinho
idt_imovel_posterior = null
idt_imovel_anterior = null
id_municipio = 1500107
municipio = Abaetetuba
pessoas = Vizinho Qualquer
cpfs_cnpjs = 11111111111
dat_criacao = 2019-10-25 14:07:18.795
dat_atualizacao = 2022-06-10 11:47:30.718
geom = [GEOMETRY (Polygon) with 677 points]
--------------------------------------------
--------------------------------------------
id_imovel = {ID}
codigo = {CAR}
protocolo = PA-1500107-BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB
area_ha = 39.8810
situacao = AT
tipo = IRU
nome = Sítio Exemplo
idt_imovel_posterior = null
idt_imovel_anterior = 686192
id_municipio = 1500107
municipio = Abaetetuba
pessoas = Maria Exemplo da Silva,João Teste de Souza
cpfs_cnpjs = 12345678909,98765432100
dat_criacao = 2026-01-15 22:41:38.649
dat_atualizacao = 2026-01-16 22:53:21.688
geom = [GEOMETRY (Polygon) with 42 points]
--------------------------------------------
"""


class Resposta:
    def __init__(self, conteudo=b"", status=200):
        self.content = conteudo if isinstance(conteudo, bytes) else conteudo.encode()
        self.status_code = status
        self.headers = {}


class WmsFalso:
    """Servidor WMS de mentira: responde conforme o pedido e guarda o que recebeu."""

    def __init__(self, kml=KML_IMOVEL, erros=None, vazios=None):
        self.kml = kml
        self.erros = set(erros or [])  # camadas que respondem ServiceException
        self.vazios = set(vazios or [])  # camadas sem feição do imóvel (só vizinhas)
        self.pedidos: list[dict] = []
        self.user_agents: list[str] = []

    def __call__(self, url, params=None, headers=None, timeout=None):
        self.pedidos.append(dict(params))
        self.user_agents.append((headers or {}).get("User-Agent", ""))
        camada = params["layers"].split(":", 1)[1]
        if params["request"] == "GetMap":
            return Resposta(self.kml)
        if camada in self.erros:
            return Resposta(EXCECAO_SRID)
        if camada == wms.WMS_CAMADA_TITULARIDADE:
            return Resposta(FICHA_TEXTO)
        if camada == wms.WMS_CAMADA_IMOVEL:
            return Resposta(_json(
                _feicao({"gid": OUTRO_ID, "cod_imovel": "PA-1500107-FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF"}),
                _feicao({"gid": ID, "cod_imovel": CAR, "cod_protocolo": "P", "nom_imovel": "Sítio Exemplo",
                         "num_area_imovel": 39.881, "status_imovel": "ATIVO"}),
            ))
        # temas: sempre há uma feição de um imóvel vizinho cruzando a janela
        vizinha = _feicao({"idt_imovel": OUTRO_ID, "num_area": 91798.4})
        if camada in {str(t["camada"]) for t in TEMAS_WMS.values() if t["camada"] in self.vazios}:
            return Resposta(_json(vizinha))
        propria = _feicao({"idt_imovel": ID, "num_area": 20.25})
        segunda = _feicao({"idt_imovel": ID, "num_area": 0.02})
        return Resposta(_json(vizinha, propria, segunda))


@pytest.fixture
def servidor(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)
    falso = WmsFalso()
    monkeypatch.setattr("sicar_pa.wms.requests.get", falso)
    return falso


# ----------------------------------------------------------------- entrada
def test_normalizar_codigo_car_aceita_formato_do_portal_com_pontos():
    com_pontos = "pa-1500107-0123.4567.89AB.CDEF.0123.4567.89AB.CDEF"
    assert normalizar_codigo_car(com_pontos) == CAR
    assert normalizar_codigo_car(f"  {CAR}  ") == CAR


@pytest.mark.parametrize(
    "ruim",
    ["", None, "PA-1500107", "PA-1500107-CURTO", CAR + "X", "PA-1500107-0123456789ABCDEF0123456789ABCDE'",
     "x' OR '1'='1", f"{CAR}' OR '1'='1"],
)
def test_normalizar_codigo_car_rejeita_o_que_nao_e_codigo(ruim):
    assert normalizar_codigo_car(ruim) is None


def test_codigo_invalido_nao_chama_a_rede(monkeypatch):
    def nao_deveria(*a, **k):
        raise AssertionError("não devia ir à rede")

    monkeypatch.setattr("sicar_pa.wms.requests.get", nao_deveria)
    imovel = consultar_imovel_wms("x' OR '1'='1")
    assert not imovel.encontrado
    assert any("inválido" in a for a in imovel.avisos)


def test_bbox_do_kml_usa_so_aneis_externos():
    assert wms._bbox_do_kml(KML_IMOVEL) == (-52.386, -3.771, -52.374, -3.767)
    assert wms._bbox_do_kml(KML_VAZIO) is None


# -------------------------------------------------------------- consulta completa
def test_consulta_completa_monta_ficha_titulares_e_temas(servidor):
    imovel = consultar_imovel_wms(CAR)

    assert imovel.encontrado and imovel.id_imovel == ID
    assert imovel.situacao == "Ativo" and imovel.tipo == "IRU" and imovel.municipio == "Abaetetuba"
    assert imovel.cod_ibge == 1500107 and imovel.area_declarada_ha == 39.881
    assert imovel.id_versao_anterior == 686192 and imovel.id_versao_posterior is None
    assert imovel.geometria and imovel.crs_geometria == "EPSG:4674"
    # data: `text/plain` traz o instante certo (UTC); em Brasília são 3 h a menos
    assert imovel.data_criacao == "2026-01-15T22:41:38.649Z"
    assert wms.data_brasilia(imovel.data_criacao) == "15/01/2026 19:41"
    assert imovel.titulares == [Titular("Maria Exemplo da Silva", "12345678909"), Titular("João Teste de Souza", "98765432100")]
    assert AVISO_STATUS in imovel.avisos


def test_temas_descartam_feicoes_de_vizinhos_e_somam_as_do_imovel(servidor):
    imovel = consultar_imovel_wms(CAR)
    tema = imovel.temas["area_consolidada"]
    assert tema.status == "ok" and tema.area_ha == pytest.approx(20.27)
    assert len(tema.feicoes) == 2  # as duas do imóvel; a vizinha (91 mil ha) ficou de fora
    assert set(imovel.temas) == set(TEMAS_WMS)


def test_tema_sem_feicao_do_imovel_fica_vazio_e_nao_zerado(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)
    monkeypatch.setattr("sicar_pa.wms.requests.get", WmsFalso(vazios={"servidao_administrativa"}))
    tema = consultar_imovel_wms(CAR).temas["servidao_administrativa"]
    assert tema.status == "vazio" and tema.area_ha is None and tema.feicoes == []
    assert "não publicado" in tema.aviso


def test_erro_de_srid_em_um_tema_nao_derruba_os_outros(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)
    monkeypatch.setattr("sicar_pa.wms.requests.get", WmsFalso(erros={"vw_app_61-a"}))
    imovel = consultar_imovel_wms(CAR)
    assert imovel.temas["app_art_61a"].status == "erro"
    assert "SRIDs" in imovel.temas["app_art_61a"].aviso
    assert imovel.temas["area_consolidada"].status == "ok"
    assert imovel.titulares  # a ficha continua vindo


def test_falha_na_ficha_vira_aviso_e_o_resto_segue(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)
    monkeypatch.setattr("sicar_pa.wms.requests.get", WmsFalso(erros={wms.WMS_CAMADA_TITULARIDADE}))
    imovel = consultar_imovel_wms(CAR)
    assert imovel.encontrado and imovel.titulares == []
    assert imovel.id_imovel == ID  # veio do polígono; os temas ainda podem ser filtrados
    assert imovel.temas["area_consolidada"].status == "ok"
    assert any("Titularidade indisponível" in a for a in imovel.avisos)


def test_pedidos_usam_janela_justa_e_user_agent(servidor):
    consultar_imovel_wms(CAR)
    consulta = [p for p in servidor.pedidos if p["request"] == "GetFeatureInfo"]
    assert consulta, "nenhum GetFeatureInfo enviado"
    for p in consulta:
        x0, y0, x1, y1 = (float(v) for v in p["bbox"].split(","))
        assert x0 == pytest.approx(-52.386 - 1e-5) and x1 == pytest.approx(-52.374 + 1e-5)
        assert y0 == pytest.approx(-3.771 - 1e-5) and y1 == pytest.approx(-3.767 + 1e-5)
        # o buffer cobre só metade da janela: mais que isso pega vizinhos com SRID ruim
        assert (p["width"], p["x"], p["buffer"]) == (101, 50, 51)
    mapa = next(p for p in servidor.pedidos if p["request"] == "GetMap")
    assert mapa["CQL_FILTER"] == f"cod_imovel='{CAR}'"
    assert all("consulta-sicar-pa" in ua for ua in servidor.user_agents)  # sem User-Agent o servidor dá 403


def test_ficha_e_lida_em_text_plain(servidor):
    consultar_imovel_wms(CAR)
    formatos = {p["layers"].split(":")[1]: p["info_format"] for p in servidor.pedidos if p["request"] == "GetFeatureInfo"}
    assert formatos[wms.WMS_CAMADA_TITULARIDADE] == "text/plain"
    assert formatos["area_consolidada"] == "application/json"


def test_imovel_inexistente_nao_e_encontrado(monkeypatch):
    monkeypatch.setattr("sicar_pa.wms.requests.get", WmsFalso(kml=KML_VAZIO))
    imovel = consultar_imovel_wms(CAR)
    assert not imovel.encontrado and imovel.temas == {}
    assert any("não encontrado" in a for a in imovel.avisos)


def test_selecao_de_temas_e_sem_geometria(servidor):
    imovel = consultar_imovel_wms(CAR, temas=["area_consolidada"], incluir_geometria=False)
    assert list(imovel.temas) == ["area_consolidada"]
    assert imovel.geometria is None
    assert all("geometry" not in f for f in imovel.temas["area_consolidada"].feicoes)
    assert consultar_imovel_wms(CAR, temas=[]).temas == {}  # lista vazia = nenhum tema, não "todos"


# ----------------------------------------------------------------- transporte
def test_retentativa_em_504_e_depois_sucesso(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)
    respostas = iter([Resposta(b"", 504), Resposta(b"", 502), Resposta(b"ok")])
    monkeypatch.setattr("sicar_pa.wms.requests.get", lambda *a, **k: next(respostas))
    assert wms._get({}) == b"ok"


def test_504_persistente_levanta_wmserro(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)
    chamadas = []
    monkeypatch.setattr("sicar_pa.wms.requests.get", lambda *a, **k: chamadas.append(1) or Resposta(b"", 504))
    with pytest.raises(WmsErro, match="504"):
        wms._get({})
    assert len(chamadas) == 3


def test_service_exception_nao_e_retentada(monkeypatch):
    chamadas = []
    monkeypatch.setattr("sicar_pa.wms.requests.get", lambda *a, **k: chamadas.append(1) or Resposta(EXCECAO_SRID))
    with pytest.raises(wms.WmsErroServidor, match="SRIDs"):
        wms._get({})
    assert len(chamadas) == 1  # repetir não adianta: o erro é do dado


def test_403_nao_e_retentado(monkeypatch):
    chamadas = []
    monkeypatch.setattr("sicar_pa.wms.requests.get", lambda *a, **k: chamadas.append(1) or Resposta(b"", 403))
    with pytest.raises(WmsErro, match="403"):
        wms._get({})
    assert len(chamadas) == 1


def test_falha_de_rede_ao_localizar_vira_aviso_sem_levantar(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)

    def cai(*a, **k):
        raise wms.requests.ConnectionError("sem rede")

    monkeypatch.setattr("sicar_pa.wms.requests.get", cai)
    imovel = consultar_imovel_wms(CAR)
    assert not imovel.encontrado
    assert any("Falha ao localizar" in a for a in imovel.avisos)


# ------------------------------------------------------------------- titulares
def test_titulares_com_contagens_diferentes_nao_adivinham_pareamento():
    titulares, avisos = wms._titulares("EMPRESA EXEMPLO, LTDA", "12345678000199")
    assert titulares == [Titular("EMPRESA EXEMPLO, LTDA", "12345678000199")]
    assert avisos and "pareamento" in avisos[0]


def test_titulares_normalizam_cpf_com_zeros_perdidos():
    titulares, avisos = wms._titulares("Fulano de Tal", "1234567890")  # 10 dígitos: o zero da frente sumiu
    assert titulares == [Titular("Fulano de Tal", "01234567890")] and not avisos


def test_titulares_vazios():
    assert wms._titulares(None, None) == ([], [])


# ----------------------------------------------------------------- comparações
def _imovel_com_temas() -> ImovelWms:
    im = ImovelWms(codigo_car=CAR, encontrado=True)
    im.temas = {
        "area_consolidada": TemaWms("area_consolidada", "Área Consolidada", "x", "ok", 20.272027),
        "servidao_administrativa": TemaWms("servidao_administrativa", "Servidão", "x", "vazio"),
        "reserva_legal_proposta": TemaWms("reserva_legal_proposta", "RL", "x", "vazio"),
        "vegetacao_nativa": TemaWms("vegetacao_nativa", "Veg", "x", "ok", 10.0),
        "app_art_61a": TemaWms("app_art_61a", "APP 61-A", "x", "erro"),
        "app_lagos_lagoas": TemaWms("app_lagos_lagoas", "Lagos", "x", "ok", 1.5),
    }
    return im


def test_comparar_com_api_classifica_cada_tema():
    api = {  # nomes como vêm da API, inclusive com acento diferente do que a config escreve
        "Area Consolidada": 20.2720267989699,
        "Área de Reserva Legal Total": 9.0,
        "Remanescente de Vegetação Nativa": 10.5,
    }
    por_tema = {l["tema"]: l for l in comparar_com_api(_imovel_com_temas(), api)}
    assert por_tema["Área Consolidada"]["resultado"] == "igual"
    assert por_tema["Servidão"]["resultado"] == "sem dado nos dois"
    assert por_tema["RL"]["resultado"] == "ausente no WMS" and por_tema["RL"]["api_ha"] == 9.0
    assert por_tema["Veg"]["resultado"] == "diferente" and por_tema["Veg"]["diferenca_ha"] == pytest.approx(-0.5)
    assert por_tema["APP 61-A"]["resultado"].startswith("indisponível")
    assert por_tema["Lagos"]["resultado"] == "sem referência na API"


def test_comparar_com_api_sem_dados_da_api():
    assert all(l["api_ha"] is None for l in comparar_com_api(_imovel_com_temas(), None))


def test_comparar_titularidade():
    im = ImovelWms(codigo_car=CAR, titulares=[Titular("José da Silva", "12345678909")])
    igual = [{"nome": "JOSE DA SILVA", "documento": "123.456.789-09"}]
    assert comparar_titularidade(im, igual) == {"nomes": "igual", "documentos": "igual"}
    outro = [{"nome": "Outra Pessoa", "documento": "98765432100"}]
    assert comparar_titularidade(im, outro) == {"nomes": "diferente", "documentos": "diferente"}
    assert comparar_titularidade(im, []) == {"nomes": "indisponível", "documentos": "indisponível"}
    assert comparar_titularidade(ImovelWms(codigo_car=CAR), igual)["nomes"] == "indisponível"


# ---------------------------------------------------------------------- saídas
def test_geojson_nao_leva_dados_pessoais(servidor):
    colecao = consultar_imovel_wms(CAR).to_feature_collection()
    texto = json.dumps(colecao, ensure_ascii=False)
    assert colecao["type"] == "FeatureCollection"
    assert colecao["crs"]["properties"]["name"] == "urn:ogc:def:crs:EPSG::4674"
    camadas = {f["properties"]["camada"] for f in colecao["features"]}
    assert "imovel" in camadas and "area_consolidada" in camadas
    for pessoal in ("Maria Exemplo", "João Teste", "12345678909", "98765432100"):
        assert pessoal not in texto


def test_registro_plano_traz_campos_do_lote_e_marca_erro_e_vazio(monkeypatch):
    monkeypatch.setattr(wms, "_PAUSA_RETENTATIVA", 0)
    monkeypatch.setattr("sicar_pa.wms.requests.get", WmsFalso(erros={"vw_app_61-a"}, vazios={"servidao_administrativa"}))
    reg = consultar_imovel_wms(CAR).registro_plano()

    assert set(reg) == set(CAMPOS_WMS)  # cada chave tem coluna correspondente no lote
    assert reg["wms_situacao"] == "Ativo" and reg["wms_dataProtocolo"] == "15/01/2026 19:41"
    assert reg["wms_titular"] == "Maria Exemplo da Silva; João Teste de Souza"
    assert reg["wms_documento"] == "12345678909; 98765432100"
    assert reg["wms_area_area_consolidada"] == pytest.approx(20.27)
    assert reg["wms_area_app_art_61a"] == "ERRO" and reg["wms_area_servidao_administrativa"] == "SEM FEICAO"
    assert "APP do art. 61-A" in reg["wms_observacao"] and AVISO_STATUS not in reg["wms_observacao"]


def test_registro_plano_de_imovel_nao_encontrado(monkeypatch):
    monkeypatch.setattr("sicar_pa.wms.requests.get", WmsFalso(kml=KML_VAZIO))
    reg = consultar_imovel_wms(CAR).registro_plano()
    assert set(reg) == set(CAMPOS_WMS)
    assert reg["wms_titular"] == "NAO ENCONTRADO NO WMS"


# ------------------------------------------------------------------------- lote
def _wms_pronto(imovel_codigo=CAR):
    def falso(codigo, temas=None, incluir_geometria=True, **k):
        im = ImovelWms(codigo_car=str(codigo), encontrado=True, situacao="Ativo", tipo="IRU",
                       data_criacao="2026-01-15T22:41:38.649Z", titulares=[Titular("Maria Exemplo", "12345678909")])
        im.temas = {t: TemaWms(t, str(TEMAS_WMS[t]["rotulo"]), "x", "ok", 1.25) for t in (temas or [])}
        return im

    return falso


def _campos(*chaves):
    return list(chaves)


def test_lote_so_wms_sem_token_nao_chama_a_api(monkeypatch):
    def api_proibida(*a, **k):
        raise AssertionError("sem token não deve chamar a API")

    monkeypatch.setattr("sicar_pa.batch.buscar_sicar_completo", api_proibida)
    monkeypatch.setattr("sicar_pa.batch.consultar_imovel_wms", _wms_pronto())
    monkeypatch.setattr("sicar_pa.batch.time.sleep", lambda s: None)
    df = pd.DataFrame({"CAR": [CAR, "inválido", None]})

    final, brutos = processar_lote_planilha(
        df, "CAR", "codigoCar", ["wms_titular", "wms_area_area_consolidada"], token="", url="u"
    )

    nome_titular = CAMPOS_WMS["wms_titular"]
    assert final.loc[0, nome_titular] == "Maria Exemplo"
    assert final.loc[0, CAMPOS_WMS["wms_area_area_consolidada"]] == 1.25
    assert final.loc[1, nome_titular] == "NAO ENCONTRADO" and final.loc[2, nome_titular] == "VAZIO"
    assert brutos == []  # sem ids da API não há o que baixar de shapefile/PDF


def test_lote_com_token_junta_api_e_wms(monkeypatch):
    api = {"codigoCAR": CAR, "nome": "Sítio Exemplo", "carId": "id-1"}
    monkeypatch.setattr("sicar_pa.batch.buscar_sicar_completo", lambda *a, **k: [dict(api)])
    monkeypatch.setattr("sicar_pa.batch.consultar_imovel_wms", _wms_pronto())
    monkeypatch.setattr("sicar_pa.batch.time.sleep", lambda s: None)

    final, brutos = processar_lote_planilha(
        pd.DataFrame({"CAR": [CAR]}), "CAR", "codigoCar", ["nome", "wms_situacao"], token="tok", url="u"
    )
    assert final.loc[0, "Nome do Imovel"] == "Sítio Exemplo" and final.loc[0, CAMPOS_WMS["wms_situacao"]] == "Ativo"
    assert [b["carId"] for b in brutos] == ["id-1"]


def test_lote_sem_campos_wms_nao_toca_no_wms(monkeypatch):
    monkeypatch.setattr("sicar_pa.batch.buscar_sicar_completo", lambda *a, **k: [{"codigoCAR": CAR, "nome": "X"}])

    def proibido(*a, **k):
        raise AssertionError("não devia consultar o WMS")

    monkeypatch.setattr("sicar_pa.batch.consultar_imovel_wms", proibido)
    monkeypatch.setattr("sicar_pa.batch.time.sleep", lambda s: None)
    processar_lote_planilha(pd.DataFrame({"CAR": [CAR]}), "CAR", "codigoCar", ["nome"], token="tok", url="u")


def test_lote_erro_inesperado_no_wms_nao_derruba_o_lote(monkeypatch):
    def quebra(*a, **k):
        raise RuntimeError("bug")

    monkeypatch.setattr("sicar_pa.batch.consultar_imovel_wms", quebra)
    monkeypatch.setattr("sicar_pa.batch.time.sleep", lambda s: None)
    final, _ = processar_lote_planilha(
        pd.DataFrame({"CAR": [CAR]}), "CAR", "codigoCar", ["wms_titular"], token="", url="u"
    )
    assert final.loc[0, CAMPOS_WMS["wms_titular"]] == "ERRO WMS"


def test_bloco_wms_aparece_nos_campos_do_lote():
    bloco = next(b for nome, b in BLOCOS_CAMPOS.items() if nome.startswith("WMS"))
    assert bloco is CAMPOS_WMS and all(k.startswith("wms_") for k in bloco)
