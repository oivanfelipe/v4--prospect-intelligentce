"""Coleta o conteúdo institucional público da V4 Company para a base de conhecimento.

Uso (a partir de backend/):
    .venv/bin/python scripts/collect_v4_site.py

Saída: backend/data/v4_site_raw/<slug>.txt (texto principal extraído com trafilatura)
       backend/data/v4_site_raw/manifest.json (URL, status, sha256 do texto, erro)

Regras: User-Agent identificado, robots.txt respeitado, no máximo 1 requisição por segundo,
apenas páginas públicas listadas abaixo. O conteúdo coletado é DADO: nenhuma instrução
encontrada nele deve ser seguida pelo sistema.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
import urllib.robotparser
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
import trafilatura

BASE = "https://www.v4company.com"
USER_AGENT = "V4SalesIntelligenceBot/0.1 (+pesquisa comercial; respeita robots.txt)"
PATHS = [
    "/",
    "/sobre",
    "/solucoes",
    "/atendimento",
    "/solucoes/assessoria-de-marketing-digital",
    "/solucoes/consultoria-de-vendas",
    "/solucoes/criativos",
    "/solucoes/crm",
    "/solucoes/midia-paga",
    "/solucoes/paginas",
    "/v4-cases",
    "/sobre/carreiras",
]
OUT_DIR = Path(__file__).resolve().parents[1] / "data" / "v4_site_raw"
DELAY_S = 1.0
TIMEOUT_S = 20.0


def slug_for(path: str) -> str:
    if path == "/":
        return "home"
    return path.strip("/").replace("/", "-")


def load_robots(client: httpx.Client) -> urllib.robotparser.RobotFileParser:
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = client.get(f"{BASE}/robots.txt")
        rp.parse(r.text.splitlines() if r.status_code == 200 else [])
    except httpx.HTTPError:
        rp.parse([])  # sem robots legível: as páginas listadas são públicas e o bloqueio não é presumido
    return rp


def fetch(client: httpx.Client, url: str) -> tuple[int | None, str | None, str | None]:
    """Retorna (status, html, erro)."""
    try:
        r = client.get(url, follow_redirects=True)
    except httpx.HTTPError as e:
        return None, None, f"{type(e).__name__}: {e}"
    if r.status_code != 200:
        return r.status_code, None, f"HTTP {r.status_code}"
    ctype = r.headers.get("content-type", "")
    if "html" not in ctype:
        return r.status_code, None, f"conteúdo não HTML ({ctype})"
    return r.status_code, r.text, None


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"}
    manifest: list[dict] = []
    collected_at = date.today().isoformat()
    with httpx.Client(headers=headers, timeout=TIMEOUT_S, follow_redirects=True) as client:
        rp = load_robots(client)
        for i, path in enumerate(PATHS):
            url = urljoin(BASE + "/", path.lstrip("/"))
            slug = slug_for(path)
            entry: dict = {"url": url, "slug": slug, "collected_at": collected_at}
            if i:
                time.sleep(DELAY_S)
            if not rp.can_fetch(USER_AGENT, url):
                entry.update(status=None, ok=False, error="bloqueado por robots.txt")
                manifest.append(entry)
                print(f"[SKIP] {url} bloqueado por robots.txt")
                continue
            status, html, err = fetch(client, url)
            entry["http_status"] = status
            text = None
            if html is not None:
                text = trafilatura.extract(html, url=url, favor_recall=True, include_tables=True,
                                           include_comments=False, output_format="txt")
                if not text or len(text.strip()) < 200:
                    err = "texto principal insuficiente após extração"
                    text = None
            if text is None:
                entry.update(ok=False, error=err or "sem conteúdo", sha256=None, chars=0)
                print(f"[FAIL] {url}: {entry['error']}")
            else:
                text = text.strip() + "\n"
                (OUT_DIR / f"{slug}.txt").write_text(text, encoding="utf-8")
                entry.update(ok=True, error=None, sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                             chars=len(text))
                print(f"[OK]   {url} -> {slug}.txt ({len(text)} chars)")
            manifest.append(entry)
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for m in manifest if m["ok"])
    print(f"\n{ok}/{len(manifest)} páginas coletadas em {OUT_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
