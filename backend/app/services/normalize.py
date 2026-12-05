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
