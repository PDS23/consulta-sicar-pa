"""Endpoints e tabelas de campos da API do portal SICAR-PA.

Ver docs/api_reference.md para a referência completa dos endpoints,
obtida a partir da aba de rede do portal oficial.
"""

# O portal emite um JWT Bearer de curta duração para uma sessão logada; não
# existe endpoint público para emitir token, então este projeto nunca embute
# um token real aqui — ele é colado em runtime pelo usuário na sidebar do app.
DEFAULT_TOKEN = ""
DEFAULT_URL = "https://portal-servicos-sistemas.semas.pa.gov.br/api/1/servicedesk-embedded-servicos-sistemas/_classId/649086b520338013be9c0e2d/buscarCARPRA"
URL_BAIXAR_SHAPEFILES = "https://portal-servicos-sistemas.semas.pa.gov.br/api/1/servicedesk-embedded-servicos-sistemas/_classId/649086b520338013be9c0e2d/baixarShapefiles"
URL_COMPLIANCE = "https://portal-servicos-sistemas.semas.pa.gov.br/api/1/servicedesk-embedded-servicos-sistemas/_classId/66901b1ac51b7731db39a904/createDraftForm?_translate=false"

BLOCOS_CAMPOS: dict[str, dict[str, str]] = {
    "Dados Gerais do Imovel": {
        "codigoCAR": "Codigo do CAR",
        "nome": "Nome do Imovel",
        "municipio": "Municipio",
        "ibgecode": "Codigo IBGE",
        "area": "Area Declarada (ha)",
        "mf": "Modulos Fiscais (MF)",
        "statusCAR": "Status do CAR",
        "condicao": "Condicao da Analise",
        "nomeCondicaoFederal": "Condicao no SICAR Federal",
    },
    "Protocolo e Recibo Oficial": {
        "codigoDoProtocolo": "Numero do Protocolo",
        "versaoDoCAR": "Versao do CAR",
        "dataProtocolo": "Data do Protocolo",
        "cpfProtocolante": "CPF do Protocolante",
        "reciboDaVersaoURL": "URL Recibo PDF Oficial",
        "carId": "ID Interno do Imovel (carId)",
    },
    "Proprietarios e Possuidores": {
        "nomeProprietario": "Nome do Titular",
        "documentoProprietario": "CPF/CNPJ do Titular",
        "tipoDominio": "Tipo de Vinculo",
        "emailProprietario": "E-mail de Contato",
    },
    "Compliance: Restricoes e Malha Fundiaria": {
        "rest_Assentamentos": "Sobreposicao: Assentamentos",
        "rest_Terras Indígenas": "Sobreposicao: Terras Indigenas",
        "rest_Unidades de Conservação": "Sobreposicao: Unid. Conservacao",
        "rest_Outros Imóveis Rurais": "Sobreposicao: Outros Imoveis",
        "rest_Áreas embargadas": "Sobreposicao: Areas Embargadas",
    },
    "Compliance: Passivo e Desmatamento Pos-2008": {
        "desm_Reserva Legal": "Desmat. Pos-2008: Reserva Legal (ha)",
        "desm_Área de Preservação Permanente": "Desmat. Pos-2008: APP (ha)",
        "desm_Área de Uso Restrito": "Desmat. Pos-2008: Uso Restrito (ha)",
        "desm_Área fora de RL, APP e AUR": "Desmat. Pos-2008: Area Alternativa (ha)",
        "passivo_Balanço de reserva legal": "A Regularizar: Balanco RL (ha)",
        "passivo_Reserva Legal a recompor": "A Regularizar: RL a recompor (ha)",
        "passivo_Área de Preservação Permanente a recompor": "A Regularizar: APP a recompor (ha)",
        "passivo_Área de Uso Restrito a recompor": "A Regularizar: Uso Restrito a recompor (ha)",
    },
}

# --- WMS/GeoServer público do SICAR-PA (sem token) -------------------------
# Ver docs/wms_reference.md. O servidor devolve 403 para clientes sem User-Agent.
URL_WMS = "https://car.semas.pa.gov.br/site/geoserver/secar-pa/wms"
WMS_USER_AGENT = "consulta-sicar-pa/1.0 (+https://github.com/PDS23/consulta-sicar-pa)"
WMS_CAMADA_IMOVEL = "vw_imovel_base_referencia"  # polígono + status; filtrável por cod_imovel
WMS_CAMADA_TITULARIDADE = "vw_imovel_geom_uni"  # titular(es), CPF/CNPJ, datas, município

# Temas por imóvel validados contra a API autenticada (áreas idênticas, 6 casas).
# `ref_api` = nome da camada correspondente em versaoDoCAR.geometrias da API.
# Ficam de fora de propósito as camadas de rios (`curso_dagua_*`): não fecham
# com a API e variam conforme a janela de consulta — ver docs/wms_reference.md.
TEMAS_WMS: dict[str, dict[str, object]] = {
    "area_consolidada": {
        "camada": "area_consolidada",
        "rotulo": "Área Consolidada",
        "ref_api": ("Área Consolidada",),
    },
    "servidao_administrativa": {
        "camada": "servidao_administrativa",
        "rotulo": "Servidão Administrativa",
        "ref_api": ("Área de Servidão Administrativa Total",),
    },
    "reserva_legal_proposta": {
        "camada": "reserva_legal_proposta",
        "rotulo": "Reserva Legal Proposta",
        "ref_api": ("Área de Reserva Legal Total", "Reserva Legal Proposta"),
    },
    "vegetacao_nativa": {
        "camada": "rel_tema_vegetacao_nativa",
        "rotulo": "Remanescente de Vegetação Nativa",
        "ref_api": ("Remanescente de Vegetação Nativa",),
    },
    "app_art_61a": {
        "camada": "vw_app_61-a",
        "rotulo": "APP do art. 61-A",
        "ref_api": ("APP segundo art. 61-A da Lei 12.651 de 2012",),
    },
    "app_lagos_lagoas": {
        "camada": "lago_lagoa_natural",
        "rotulo": "APP de Lagos e Lagoas Naturais",
        "ref_api": ("Área de Preservação Permanente de Lagos e Lagoas Naturais",),
    },
}

# Campos do lote vindos do WMS (sem token). O prefixo `wms_` separa o que veio
# da API autenticada do que veio do WMS, que pode divergir (ex.: status defasado).
CAMPOS_WMS: dict[str, str] = {
    "wms_situacao": "WMS: Situacao do CAR (pode estar defasada)",
    "wms_dataProtocolo": "WMS: Data do Protocolo (Brasilia)",
    "wms_titular": "WMS: Nome do(s) Titular(es)",
    "wms_documento": "WMS: CPF/CNPJ do(s) Titular(es)",
    "wms_tipo": "WMS: Tipo do Imovel (IRU/AST/PCT)",
    **{f"wms_area_{chave}": f"WMS: {tema['rotulo']} (ha)" for chave, tema in TEMAS_WMS.items()},
    "wms_observacao": "WMS: Observacoes (temas indisponiveis)",
}
BLOCOS_CAMPOS["WMS (sem token): Titularidade e Areas por Tema"] = CAMPOS_WMS

# A API espera um nome de campo de payload diferente dependendo do modo de
# busca escolhido — este mapa traduz a opção exibida na UI para esse campo.
MAPA_PAYLOAD_PARAMETROS: dict[str, str] = {
    "Codigo do CAR": "codigoCar",
    "CPF/CNPJ do Proprietario": "cpfCnpjProprietario",
    "CPF do Cadastrante/Protocolante": "cpfCadastrante",
}
