"""Normalização determinística (sem IA). Núcleo compartilhado: CNPJ, domínio, telefone, nomes.

O módulo de importação estende com dinheiro, cidade/UF e mapeamento de cabeçalhos.
"""
import re
import unicodedata
from urllib.parse import urlparse

_CNPJ_CLEAN = re.compile(r"[^0-9A-Za-z]")
CNPJ_REGEX = re.compile(r"\b[0-9A-Z]{2}\.?[0-9A-Z]{3}\.?[0-9A-Z]{3}/?[0-9A-Z]{4}-?\d{2}\b")
_W1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
_W2 = [6] + _W1


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def clean_cnpj(value: str | None) -> str | None:
    if not value:
        return None
    v = _CNPJ_CLEAN.sub("", str(value)).upper()
    if v.isdigit() and len(v) < 14:
        v = v.zfill(14)  # planilhas costumam perder zeros à esquerda
    return v if len(v) == 14 else None


def _dv(base: str, weights: list[int]) -> int:
    total = sum((ord(c) - 48) * w for c, w in zip(base, weights, strict=True))
    r = total % 11
    return 0 if r < 2 else 11 - r


def is_valid_cnpj(value: str | None) -> bool:
    """Valida CNPJ numérico e alfanumérico (IN RFB 2.229/2024: valor = ord(c) - 48)."""
    v = clean_cnpj(value)
    if not v or not re.fullmatch(r"[0-9A-Z]{12}\d{2}", v) or len(set(v)) == 1:
        return False
    return _dv(v[:12], _W1) == int(v[12]) and _dv(v[:13], _W2) == int(v[13])


def format_cnpj(v: str) -> str:
    return f"{v[:2]}.{v[2:5]}.{v[5:8]}/{v[8:12]}-{v[12:]}"


def find_cnpjs(text: str) -> list[str]:
    """Extrai CNPJs válidos de um texto (rodapé, políticas, snippets)."""
    out: list[str] = []
    for m in CNPJ_REGEX.finditer(text.upper()):
        c = clean_cnpj(m.group())
        if c and is_valid_cnpj(c) and c not in out:
            out.append(c)
    return out


_SOCIAL = ("facebook.com", "instagram.com", "linkedin.com", "wa.me", "whatsapp.com", "youtube.com",
           "twitter.com", "x.com", "tiktok.com", "linktr.ee", "google.com", "goo.gl", "bit.ly")


def normalize_url(value: str | None) -> str | None:
    if not value:
        return None
    v = str(value).strip().strip("/").replace(" ", "")
    if not v or "@" in v.split("/")[0]:
        return None
    if not re.match(r"^https?://", v, re.I):
        v = "https://" + v
    p = urlparse(v)
    if not p.hostname or "." not in p.hostname:
        return None
    return f"{p.scheme.lower()}://{p.hostname.lower()}{p.path.rstrip('/')}"


def extract_domain(value: str | None) -> str | None:
    """Domínio principal sem www. Retorna None para redes sociais/encurtadores (não são o site da empresa)."""
    url = normalize_url(value)
    if not url:
        return None
    host = urlparse(url).hostname or ""
    host = host[4:] if host.startswith("www.") else host
    if any(host == s or host.endswith("." + s) for s in _SOCIAL):
        return None
    return host


def normalize_phone(value: str | None) -> str | None:
    """Telefone BR em E.164 sem '+': 55 + DDD + número (10 ou 11 dígitos nacionais)."""
    if not value:
        return None
    d = re.sub(r"\D", "", str(value))
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("55") and len(d) in (12, 13):
        d = d[2:]
    if d.startswith("0") and len(d) in (11, 12):
        d = d[1:]  # 0 + DDD
    if len(d) not in (10, 11) or d[:2] in ("00", "01", "10"):
        return None
    if len(d) == 11 and d[2] != "9":
        return None
    return "55" + d


def split_phones(value: str | None) -> list[str]:
    if not value:
        return []
    parts = re.split(r"[;,/|\n]| e | ou ", str(value))
    out = []
    for p in parts:
        n = normalize_phone(p)
        if n and n not in out:
            out.append(n)
    return out


_LEGAL_SUFFIX = re.compile(
    r"\b(ltda|me|epp|eireli|s\.?a\.?|s/a|sa|cia|companhia|comercio|comércio|industria|indústria|servicos|"
    r"serviços|limitada|holding|participacoes|participações|do brasil|brasil|e)\b\.?", re.I)


def normalize_name(value: str | None) -> str | None:
    if not value:
        return None
    v = re.sub(r"\s+", " ", str(value)).strip(" -.,;")
    if not v:
        return None
    return v if not v.isupper() or len(v) <= 4 else v.title()


def name_key(value: str | None) -> str | None:
    """Chave de comparação: sem acento, minúscula, sem sufixos societários e pontuação."""
    if not value:
        return None
    v = strip_accents(str(value)).lower()
    v = _LEGAL_SUFFIX.sub(" ", v)
    v = re.sub(r"[^a-z0-9 ]", " ", v)
    v = re.sub(r"\s+", " ", v).strip()
    return v or None


# ---------------------------------------------------------------- importação: números, dinheiro, UF, cidade
_UF_BY_NAME: dict[str, str] = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM", "bahia": "BA", "ceara": "CE",
    "distrito federal": "DF", "espirito santo": "ES", "goias": "GO", "maranhao": "MA", "mato grosso": "MT",
    "mato grosso do sul": "MS", "minas gerais": "MG", "para": "PA", "paraiba": "PB", "parana": "PR",
    "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ", "rio grande do norte": "RN",
    "rio grande do sul": "RS", "rondonia": "RO", "roraima": "RR", "santa catarina": "SC", "sao paulo": "SP",
    "sergipe": "SE", "tocantins": "TO",
}
UFS: frozenset[str] = frozenset(_UF_BY_NAME.values())
_PT_PREPOSITIONS = frozenset({"de", "da", "do", "das", "dos", "e", "em"})
_MONEY_UNITS: dict[str, float] = {
    "": 1.0, "mil": 1e3, "k": 1e3, "mi": 1e6, "milhao": 1e6, "milhoes": 1e6, "m": 1e6,
    "bi": 1e9, "bilhao": 1e9, "bilhoes": 1e9,
}
_PERIOD_RE = re.compile(
    r"/\s*(?:mes|ano)\b|\b(?:por|ao|a|de|do|da|em)\s+(?:mes|ano)\b|\b(?:mensais?|mes|anuais?|ano)\b")


def _to_number_br(token: str) -> float | None:
    """Número no formato brasileiro ('1.234,56') ou internacional ('1234.56'); ponto único com 3 dígitos = milhar."""
    s = token.strip()
    if not re.fullmatch(r"\d+(?:[.,]\d+)*", s):
        return None
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if s.count(",") > 1 else s.replace(",", ".")
    elif "." in s and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def parse_int(value) -> int | None:
    """Inteiro de quantidade (funcionários, equipe). Faixas ('10-50') e textos ambíguos retornam None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value)
    tokens = re.findall(r"\d[\d.,]*", str(value))
    if len(tokens) != 1:
        return None
    n = _to_number_br(tokens[0])
    return int(n) if n is not None else None


def _money_chunk(chunk: str) -> tuple[float, float] | None:
    m = re.fullmatch(r"\s*(\d[\d.,]*)\s*([a-z]*)\s*", chunk)
    if not m:
        return None
    mult = _MONEY_UNITS.get(m.group(2))
    num = _to_number_br(m.group(1))
    if mult is None or num is None:
        return None
    return num, mult


def _money_values(value) -> list[float] | None:
    """Um ou dois valores (faixa) já multiplicados pela unidade. Texto sem período (mensal/anual)."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return [float(value)] if value >= 0 else None
    text = strip_accents(str(value)).lower()
    text = re.sub(r"r\$|\brs\b", " ", text)
    text = _PERIOD_RE.sub(" ", text)
    first_digit = re.search(r"\d", text)  # ignora rótulos antes do número: "faturamento mensal de 1,2 mi"
    if not first_digit:
        return None
    text = re.sub(r"\s+", " ", text[first_digit.start():]).strip(" .;/")
    if not text:
        return None
    parts = [p for p in re.split(r"\s*(?:-|–|—|\bate\b|\ba\b|\be\b)\s*", text) if p.strip()]
    if not parts or len(parts) > 2:
        return None
    parsed = [_money_chunk(p) for p in parts]
    if any(p is None for p in parsed):
        return None
    if len(parsed) == 2:
        (lo_n, lo_m), (hi_n, hi_m) = parsed  # type: ignore[misc]
        if lo_m == 1.0 and hi_m != 1.0:  # "100-500 mil": a unidade vale para a faixa toda
            lo_m = hi_m
        return sorted([lo_n * lo_m, hi_n * hi_m])
    n, m = parsed[0]  # type: ignore[misc]
    return [n * m]


def parse_money(value) -> float | None:
    """'R$ 1.234,56', '1,2 mi', '300 mil', '1.5M', 100000. Faixas ('100k-500k') retornam o ponto médio."""
    vals = _money_values(value)
    if not vals:
        return None
    return round(sum(vals) / len(vals), 2)


def parse_money_range(value) -> tuple[float, float] | None:
    """Faixa '100k-500k' / '100 mil a 500 mil' → (min, max). Valor único → None."""
    vals = _money_values(value)
    if not vals or len(vals) != 2:
        return None
    return vals[0], vals[1]


def detect_money_period(value) -> str | None:
    """'mensal' | 'anual' | None, a partir de textos como '/mês', 'por ano', 'anual'."""
    if value is None:
        return None
    t = strip_accents(str(value)).lower()
    if re.search(r"\b(?:anual|anuais|ano|por ano|ao ano)\b|/\s*ano\b", t):
        return "anual"
    if re.search(r"\b(?:mensal|mensais|mes|por mes|ao mes)\b|/\s*(?:mes|m)\b", t):
        return "mensal"
    return None


def normalize_state(value) -> str | None:
    """Sigla ou nome por extenso (com/sem acento) → UF de 2 letras. Não reconhecido → None."""
    if value is None:
        return None
    v = strip_accents(str(value)).strip().lower()
    v = re.sub(r"^(?:estado|uf)\s+(?:de|do|da)\s+", "", v)
    v = re.sub(r"\s+", " ", v).strip(" .-/")
    if not v:
        return None
    if len(v) == 2 and v.upper() in UFS:
        return v.upper()
    return _UF_BY_NAME.get(v)


def _title_pt(text: str) -> str:
    out: list[str] = []
    for i, word in enumerate(re.sub(r"\s+", " ", text).strip().split(" ")):
        lw = word.lower()
        if i > 0 and lw in _PT_PREPOSITIONS:
            out.append(lw)
        else:
            out.append("-".join(p[:1].upper() + p[1:] for p in lw.split("-")))
    return " ".join(out)


_CITY_UF_PATTERNS = (
    re.compile(r"^(?P<city>.+?)\s*\(\s*(?P<uf>[^()]+?)\s*\)$"),
    re.compile(r"^(?P<city>.+?)\s*[/\-–,|]\s*(?P<uf>[^/\-–,|]+)$"),
)


def split_city_state(value) -> tuple[str | None, str | None]:
    """'Cidade/UF', 'Cidade - UF', 'Cidade, UF', 'Cidade (UF)' → (Cidade, UF). Sem UF reconhecível → (Cidade, None)."""
    if value is None:
        return None, None
    v = re.sub(r"\s+", " ", str(value)).strip(" ,;.")
    if not v:
        return None, None
    for pattern in _CITY_UF_PATTERNS:
        m = pattern.match(v)
        if m:
            uf = normalize_state(m.group("uf"))
            if uf:
                city = m.group("city").strip(" ,;.-/")
                return (_title_pt(city) if city else None), uf
    return _title_pt(v), None


def normalize_city(value) -> str | None:
    """Nome de cidade em title case pt-BR (preposições minúsculas). Ignora sufixo de UF."""
    city, _ = split_city_state(value)
    return city
