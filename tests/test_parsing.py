from sicar_pa.parsing import g, normalizar_cpf_cnpj, safe_dict


def test_safe_dict_returns_dict_unchanged():
    assert safe_dict({"a": 1}) == {"a": 1}


def test_safe_dict_returns_empty_for_non_dict():
    assert safe_dict(None) == {}
    assert safe_dict([1, 2, 3]) == {}
    assert safe_dict("string") == {}


def test_g_returns_value_when_present():
    assert g({"a": 1}, "a") == 1


def test_g_returns_default_when_missing_or_none():
    assert g({"a": None}, "a", default="fallback") == "fallback"
    assert g({}, "missing", default="fallback") == "fallback"


def test_g_returns_default_for_non_dict_input():
    assert g(None, "a", default="fallback") == "fallback"


def test_normalizar_cpf_pads_to_11_digits():
    assert normalizar_cpf_cnpj("123.456.789-01") == "12345678901"
    assert normalizar_cpf_cnpj("1") == "00000000001"


def test_normalizar_cnpj_pads_to_14_digits():
    assert normalizar_cpf_cnpj("12.345.678/0001-95") == "12345678000195"


def test_normalizar_cpf_cnpj_returns_none_for_empty_or_invalid():
    assert normalizar_cpf_cnpj("") is None
    assert normalizar_cpf_cnpj(None) is None
    assert normalizar_cpf_cnpj("abc-def") is None


def test_numero_br_aceita_virgula_decimal_e_numeros():
    from sicar_pa.parsing import numero_br

    assert numero_br("20,2720267989699") == 20.2720267989699
    assert numero_br("1.234,5") == 1234.5
    assert numero_br(3) == 3.0 and numero_br("7.5") == 7.5
    assert numero_br("") is None and numero_br(None) is None and numero_br("abc") is None
    assert numero_br(True) is None


def test_chave_nome_ignora_acento_caixa_e_espacos():
    from sicar_pa.parsing import chave_nome

    assert chave_nome("  Área  de Preservação ") == chave_nome("area de preservacao") == "area de preservacao"


def test_data_brasilia_converte_de_utc_inclusive_no_horario_de_verao_antigo():
    from sicar_pa.parsing import data_brasilia

    assert data_brasilia("2026-01-15T22:41:38.649Z") == "15/01/2026 19:41"
    assert data_brasilia("2026-01-15 22:41:38.649") == "15/01/2026 19:41"  # sem fuso = UTC
    assert data_brasilia("2016-12-01T01:00:00Z") == "30/11/2016 23:00"  # horário de verão (UTC-2) ainda existia
    assert data_brasilia(None) is None and data_brasilia("lixo") is None
