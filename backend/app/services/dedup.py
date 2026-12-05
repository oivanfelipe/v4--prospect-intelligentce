"""Deduplicação de empresas.

Regras:
- CNPJ igual ⇒ mesma empresa (certeza).
- Domínio igual ⇒ mesma empresa somente se os nomes forem compatíveis (ou um dos lados não tiver nome) e
  não houver CNPJs válidos diferentes. Caso contrário vira candidato.
- Telefone igual sozinho NUNCA funde: vira candidato ("telefone compartilhado").
- Nome muito parecido (≥ 92) + mesma cidade ⇒ candidato.
- Ambiguidade (mais de uma empresa compatível) ⇒ não funde; quem chama cria empresa nova e registra candidatos.

Funções não fazem commit (exceto nenhuma; quem chama comita).
"""
import uuid
from typing import Any

from rapidfuzz import fuzz
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.sql.schema import Table

from app.db import Base
from app.enums import DuplicateStatus
from app.models import Company, CompanyIdentifier, CompanyProfile, DuplicateCandidate
from app.pipeline import queue
from app.services import normalize as nz
from app.services.audit import audit

Candidate = tuple[Company, float, list[str]]

NAME_COMPAT_MIN = 70
NAME_SIMILAR_MIN = 92
_MERGE_TEXT_FIELDS = ("legal_name", "domain", "website", "phone", "city", "state", "segment", "subsegment",
                      "business_model", "origin_detail", "notes")
_PROFILE_FIELDS = ("cadastral", "financial", "ticket", "marketing", "business")
_EXCLUDED_CHILD_TABLES = {"companies", "company_profiles", "duplicate_candidates"}


def _cnpj_conflict(a: str | None, b: str | None) -> bool:
    return bool(a and b and a != b and nz.is_valid_cnpj(a) and nz.is_valid_cnpj(b))


def _names_compatible(a_names: list[str | None], b_names: list[str | None]) -> bool:
    ak = [k for k in (nz.name_key(x) for x in a_names if x) if k]
    bk = [k for k in (nz.name_key(x) for x in b_names if x) if k]
    if not ak or not bk:
        return True  # um dos lados sem nome: não há conflito
    return any(fuzz.token_set_ratio(x, y) >= NAME_COMPAT_MIN for x in ak for y in bk)


def _phones_of(n: dict[str, Any]) -> list[str]:
    phones = list(n.get("phones") or [])
    if n.get("phone") and n["phone"] not in phones:
        phones.append(n["phone"])
    return phones


def _base_filters(exclude_id: uuid.UUID | None) -> list[Any]:
    filters: list[Any] = [Company.merged_into_id.is_(None)]
    if exclude_id is not None:
        filters.append(Company.id != exclude_id)
    return filters


class _Bag:
    """Acumula candidatos por empresa, somando motivos e mantendo a maior similaridade."""

    def __init__(self) -> None:
        self.items: dict[uuid.UUID, list[Any]] = {}

    def add(self, company: Company, similarity: float, reason: str) -> None:
        entry = self.items.setdefault(company.id, [company, 0.0, []])
        entry[1] = max(entry[1], round(similarity, 3))
        if reason not in entry[2]:
            entry[2].append(reason)

    def result(self, exclude: uuid.UUID | None = None) -> list[Candidate]:
        out = [(c, s, r) for cid, (c, s, r) in self.items.items() if cid != exclude]
        return sorted(out, key=lambda t: t[1], reverse=True)


def _soft_candidates(db: Session, n: dict[str, Any], bag: _Bag, exclude_id: uuid.UUID | None) -> None:
    phones = _phones_of(n)
    if phones:
        by_identifier = db.execute(
            select(Company).join(CompanyIdentifier, CompanyIdentifier.company_id == Company.id)
            .where(CompanyIdentifier.kind == "phone", CompanyIdentifier.value.in_(phones),
                   *_base_filters(exclude_id))
        ).scalars().all()
        by_column = db.scalars(select(Company).where(Company.phone.in_(phones), *_base_filters(exclude_id))).all()
        for c in {c.id: c for c in [*by_identifier, *by_column]}.values():
            bag.add(c, 0.5, "telefone compartilhado")

    name = n.get("name") or n.get("legal_name")
    city = n.get("city")
    nk = nz.name_key(name)
    if nk and city:
        for c in db.scalars(select(Company).where(Company.city == city, *_base_filters(exclude_id))).all():
            ck = nz.name_key(c.name)
            if ck:
                score = fuzz.ratio(nk, ck)
                if score >= NAME_SIMILAR_MIN:
                    bag.add(c, score / 100, "nome muito semelhante")
                    bag.add(c, score / 100, "mesma cidade")


def find_existing(db: Session, normalized: dict[str, Any], *, exclude_id: uuid.UUID | None = None,
                  ) -> tuple[Company | None, list[Candidate]]:
    """Procura empresa existente para uma linha normalizada.

    Retorna (empresa_certa | None, candidatos). Candidatos não incluem a empresa retornada.
    """
    bag = _Bag()
    cnpj = normalized.get("cnpj")
    domain = normalized.get("domain")
    names = [normalized.get("name"), normalized.get("legal_name")]

    if cnpj:
        exact = db.scalars(select(Company).where(Company.cnpj == cnpj, *_base_filters(exclude_id))
                           .order_by(Company.created_at)).all()
        if exact:
            main = exact[0]
            for other in exact[1:]:
                bag.add(other, 1.0, "mesmo CNPJ")
            _soft_candidates(db, normalized, bag, exclude_id)
            return main, bag.result(exclude=main.id)

    if domain:
        same_domain = db.scalars(select(Company).where(Company.domain == domain, *_base_filters(exclude_id))
                                 .order_by(Company.created_at)).all()
        compatible: list[Company] = []
        for c in same_domain:
            if _cnpj_conflict(cnpj, c.cnpj):
                bag.add(c, 0.6, "mesmo domínio")
                bag.add(c, 0.6, "CNPJs diferentes")
            elif _names_compatible(names, [c.name, c.legal_name]):
                compatible.append(c)
            else:
                bag.add(c, 0.7, "mesmo domínio")
                bag.add(c, 0.7, "nomes diferentes")
        if len(compatible) == 1:
            main = compatible[0]
            _soft_candidates(db, normalized, bag, exclude_id)
            return main, bag.result(exclude=main.id)
        for c in compatible:  # ambíguo: não funde
            bag.add(c, 0.9, "mesmo domínio")
            bag.add(c, 0.9, "ambíguo: mais de uma empresa com o mesmo domínio")

    _soft_candidates(db, normalized, bag, exclude_id)
    return None, bag.result()


def exact_matches(db: Session, normalized: dict[str, Any]) -> list[Company]:
    """CNPJ ou domínio exatamente iguais (base do 409 do cadastro individual)."""
    conds = []
    if normalized.get("cnpj"):
        conds.append(Company.cnpj == normalized["cnpj"])
    if normalized.get("domain"):
        conds.append(Company.domain == normalized["domain"])
    if not conds:
        return []
    return list(db.scalars(select(Company).where(or_(*conds), Company.merged_into_id.is_(None))
                           .order_by(Company.created_at)).all())


def _pair(x: uuid.UUID, y: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    return (x, y) if x < y else (y, x)


def register_candidates(db: Session, company: Company, candidates: list[Candidate]) -> int:
    """Grava DuplicateCandidate pendentes (par ordenado a<b, sem duplicar). Retorna quantos foram criados."""
    created = 0
    for other, similarity, reasons in candidates:
        if other.id == company.id:
            continue
        a, b = _pair(company.id, other.id)
        exists = db.scalar(select(DuplicateCandidate.id).where(
            DuplicateCandidate.company_a_id == a, DuplicateCandidate.company_b_id == b))
        if exists is not None:
            continue
        db.add(DuplicateCandidate(company_a_id=a, company_b_id=b, similarity=round(similarity, 3),
                                  reasons=list(reasons), status=DuplicateStatus.pendente.value))
        created += 1
    db.flush()
    return created


def _move_rows(db: Session, table: Table, drop_id: uuid.UUID, keep_id: uuid.UUID) -> int:
    """Move linhas de `table` de drop para keep. Em conflito de unicidade, descarta a linha de drop."""
    (pk,) = list(table.primary_key.columns)
    ids = db.execute(select(pk).where(table.c.company_id == drop_id)).scalars().all()
    moved = 0
    for pid in ids:
        try:
            with db.begin_nested():
                db.execute(update(table).where(pk == pid).values(company_id=keep_id))
            moved += 1
        except IntegrityError:
            db.execute(delete(table).where(pk == pid))
    return moved


def _company_child_tables() -> list[Table]:
    tables = []
    for t in Base.metadata.sorted_tables:
        if t.name in _EXCLUDED_CHILD_TABLES or "company_id" not in t.c:
            continue
        if any(fk.column.table.name == "companies" for fk in t.c.company_id.foreign_keys):
            tables.append(t)
    return tables


def merge_companies(db: Session, keep: Company, drop: Company, user) -> Company:
    """Funde `drop` em `keep`. Move filhos, preenche campos vazios de keep e marca drop.merged_into_id.

    Recusa CNPJs válidos diferentes. Não faz commit.
    """
    if keep.id == drop.id:
        raise ValueError("Não é possível mesclar uma empresa com ela mesma")
    if _cnpj_conflict(keep.cnpj, drop.cnpj):
        raise ValueError("Empresas com CNPJs válidos diferentes não podem ser mescladas")

    queue.cancel_company_tasks(db, drop.id)
    moved: dict[str, int] = {}
    for table in _company_child_tables():
        count = _move_rows(db, table, drop.id, keep.id)
        if count:
            moved[table.name] = count

    # candidatos entre as duas empresas viram "mesclada"; os demais são reapontados para keep
    for dc in db.scalars(select(DuplicateCandidate).where(
            (DuplicateCandidate.company_a_id == drop.id) | (DuplicateCandidate.company_b_id == drop.id))).all():
        other = dc.company_b_id if dc.company_a_id == drop.id else dc.company_a_id
        if other == keep.id:
            dc.status = DuplicateStatus.mesclada.value
            dc.resolved_by = getattr(user, "id", None)
            continue
        a, b = _pair(keep.id, other)
        clash = db.scalar(select(DuplicateCandidate.id).where(
            DuplicateCandidate.company_a_id == a, DuplicateCandidate.company_b_id == b))
        if clash is not None:
            db.delete(dc)
        else:
            dc.company_a_id, dc.company_b_id = a, b
    db.flush()

    if drop.cnpj and not keep.cnpj:
        keep.cnpj = drop.cnpj
    for attr in _MERGE_TEXT_FIELDS:
        if not getattr(keep, attr) and getattr(drop, attr):
            setattr(keep, attr, getattr(drop, attr))
    if drop.profile is not None:
        if keep.profile is None:
            keep.profile = CompanyProfile()
        for attr in _PROFILE_FIELDS:
            if not getattr(keep.profile, attr) and getattr(drop.profile, attr):
                setattr(keep.profile, attr, getattr(drop.profile, attr))

    drop.merged_into_id = keep.id
    db.flush()
    audit(db, "company.merge", actor_id=getattr(user, "id", None), entity="company", entity_id=keep.id,
          merged_from=str(drop.id), moved=moved)
    return keep


def list_duplicates(db: Session, status: str = DuplicateStatus.pendente.value, limit: int = 200,
                    ) -> list[DuplicateCandidate]:
    return list(db.scalars(select(DuplicateCandidate).where(DuplicateCandidate.status == status)
                           .order_by(DuplicateCandidate.similarity.desc(), DuplicateCandidate.id)
                           .limit(limit)).all())
