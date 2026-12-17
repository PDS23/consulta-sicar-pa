from sicar_pa.client import buscar_sicar_completo, extrair_atributos_registro
from sicar_pa.config import DEFAULT_URL, URL_COMPLIANCE


class FakeResponse:
    def __init__(self, status_code=200, json_data=None):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.headers = {}

    def json(self):
        return self._json_data


IMOVEL_BRUTO = {
    "_id": "car-123",
    "codigoCAR": "PA-1500107-XXXX",
    "nome": "Fazenda Exemplo",
    "municipio": "Belém",
    "area": 120.5,
    "statusCAR": "Ativo",
    "condicao": "Pendente",
    "versaoDoCAR": {
        "codigoDoProtocolo": "PROTO-1",
        "cpfProtocolante": "12345678901",
        "condicao": {"nomeCondicaoFederal": "Ativo"},
    },
}

COMPLIANCE_RESPONSE = {
    "object": {
        "_id": "form-1",
        "consultaGeral": {
            "restricoesAmbientais": [{"origem": "Assentamentos", "sobreposicoes": "❌ Não"}],
            "areasDesmatadasPos2008": [{"valoresReferentesAsAreasDesmatadasPos2008": "Reserva Legal", "area": 3.2}],
            "descricaoDasAreasARegularizar": [],
            "demonstrativoPRA": {"_id": "pdf-1", "name": "Demonstrativo.pdf"},
        },
    }
}


def test_extrair_atributos_registro_sem_compliance_quando_sem_car_id():
    reg = extrair_atributos_registro({"codigoCAR": "PA-000", "nome": "Sem ID"}, token="tok")
    assert reg["codigoCAR"] == "PA-000"
    assert reg["carId"] is None
    assert "rest_Assentamentos" not in reg


def test_extrair_atributos_registro_inclui_compliance(monkeypatch):
    def fake_post(url, json=None, headers=None, timeout=None):
        assert url == URL_COMPLIANCE
        return FakeResponse(200, COMPLIANCE_RESPONSE)

    monkeypatch.setattr("sicar_pa.client.requests.post", fake_post)

    reg = extrair_atributos_registro(IMOVEL_BRUTO, token="tok")

    assert reg["codigoCAR"] == "PA-1500107-XXXX"
    assert reg["carId"] == "car-123"
    assert reg["rest_Assentamentos"] == "Não"
    assert reg["desm_Reserva Legal"] == 3.2
    assert reg["idDemonstrativo"] == "pdf-1"
    assert reg["idObjetoFormulario"] == "form-1"


def test_buscar_sicar_completo_retorna_lista_vazia_sem_valor():
    assert buscar_sicar_completo("codigoCar", "", token="tok") == []


def test_buscar_sicar_completo_encadeia_busca_e_compliance(monkeypatch):
    def fake_post(url, json=None, headers=None, timeout=None):
        if url == DEFAULT_URL:
            return FakeResponse(200, {"dados": [IMOVEL_BRUTO]})
        if url == URL_COMPLIANCE:
            return FakeResponse(200, COMPLIANCE_RESPONSE)
        raise AssertionError(f"unexpected url: {url}")

    monkeypatch.setattr("sicar_pa.client.requests.post", fake_post)

    resultados = buscar_sicar_completo("codigoCar", "PA-1500107-XXXX", token="tok")

    assert len(resultados) == 1
    assert resultados[0]["codigoCAR"] == "PA-1500107-XXXX"
    assert resultados[0]["rest_Assentamentos"] == "Não"


def test_buscar_sicar_completo_retorna_vazio_em_erro_http(monkeypatch):
    monkeypatch.setattr("sicar_pa.client.requests.post", lambda *a, **k: FakeResponse(500, {}))
    assert buscar_sicar_completo("codigoCar", "PA-1500107-XXXX", token="tok") == []


ITEM_COM_VERSAO = {
    "codigoCAR": "PA-1500107-XXXX",
    "versaoDoCAR": {
        "dataProtocolo": "2026-01-15T22:41:38.649Z",
        "municipio": {"ibgecode": 1500602},
        "geometrias": {
            "shapes": [
                {
                    "camadasVetorizadas": [{"nome": "Área Consolidada", "area": "20,2720267989699"}],
                    "camadasCalculos": [
                        {"nome": "APP Total", "area": 7.75},
                        {"nome": "Sem área", "area": None},
                        {"nome": "Área Consolidada", "area": "99,0"},  # repetida: vale a primeira
                    ],
                }
            ]
        },
        "informacoesCar": {
            "dadosPropriedadePosse": {
                "tabelaImovelRepresentante": [
                    {"nome": "Fulana Exemplo", "documento": "12345678909", "tipo": "Proprietário"},
                    {"nome": "Beltrano Teste", "documento": "98765432100"},
                ]
            }
        },
    },
}


def test_extrair_atributos_registro_le_areas_por_camada():
    reg = extrair_atributos_registro(ITEM_COM_VERSAO)
    assert reg["areas_camadas"] == {"Área Consolidada": 20.2720267989699, "APP Total": 7.75}


def test_extrair_atributos_registro_le_data_do_protocolo_e_ibge_dentro_de_versao_do_car():
    reg = extrair_atributos_registro(ITEM_COM_VERSAO)
    assert reg["dataProtocolo"] == "15/01/2026 19:41"  # UTC → Brasília
    assert reg["ibgecode"] == 1500602


def test_extrair_atributos_registro_le_todos_os_proprietarios_no_caminho_atual():
    reg = extrair_atributos_registro(ITEM_COM_VERSAO)
    assert [p["nome"] for p in reg["proprietarios"]] == ["Fulana Exemplo", "Beltrano Teste"]
    assert reg["nomeProprietario"] == "Fulana Exemplo"
    assert reg["documentoProprietario"] == "12345678909"
    assert reg["tipoDominio"] == "Proprietário"


def test_extrair_atributos_registro_mantem_o_caminho_antigo_dos_proprietarios_como_reserva():
    tabela = [{"nome": "Antigo Formato", "documento": "11122233344", "tipo": "Possuidor"}]
    item = {"versaoDoCAR": {"informacoesCar": {"dadosPropriedadePosse": {
        "formularioDominioImovelRepresent": {"tabelaImovelRepresentante": tabela}}}}}
    reg = extrair_atributos_registro(item)
    assert reg["nomeProprietario"] == "Antigo Formato" and len(reg["proprietarios"]) == 1


def test_extrair_atributos_registro_sem_versao_nao_quebra():
    reg = extrair_atributos_registro({"codigoCAR": "PA-1"})
    assert reg["areas_camadas"] == {} and reg["proprietarios"] == []
    assert reg["dataProtocolo"] is None and reg["ibgecode"] is None
