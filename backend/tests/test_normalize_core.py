from app.services.normalize import (
    extract_domain, find_cnpjs, is_valid_cnpj, name_key, normalize_phone, split_phones,
)


def test_cnpj_numeric():
    assert is_valid_cnpj("19.131.243/0001-97")
    assert is_valid_cnpj("19131243000197")
    assert not is_valid_cnpj("19131243000198")
    assert not is_valid_cnpj("11111111111111")


def test_cnpj_alphanumeric():
    # exemplo oficial da Receita Federal: 12.ABC.345/01DE-35
    assert is_valid_cnpj("12.ABC.345/01DE-35")
    assert not is_valid_cnpj("12.ABC.345/01DE-36")


def test_find_cnpjs_in_text():
    txt = "Empresa XYZ Ltda - CNPJ: 19.131.243/0001-97 | Rua A, 10. Outro 00.000.000/0000-00"
    assert find_cnpjs(txt) == ["19131243000197"]


def test_domain():
    assert extract_domain("WWW.Exemplo.com.br/contato") == "exemplo.com.br"
    assert extract_domain("https://instagram.com/empresa") is None
    assert extract_domain("contato@empresa.com") is None


def test_phone():
    assert normalize_phone("(11) 98765-4321") == "5511987654321"
    assert normalize_phone("+55 11 3333-4444") == "551133334444"
    assert normalize_phone("011 3333-4444") == "551133334444"
    assert normalize_phone("123") is None
    assert split_phones("(11) 3333-4444 / (11) 98765-4321") == ["551133334444", "5511987654321"]


def test_name_key():
    assert name_key("Padaria São João LTDA - ME") == name_key("PADARIA SAO JOAO")
