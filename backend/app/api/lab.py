"""Laboratório de inteligência (administrador): amostras, revisões, regras, exemplos e métricas."""
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.intelligence import report_out
from app.db import get_db
from app.enums import Stage
from app.models import Company, IntelligenceReport, StrategyRule, User
from app.pipeline import queue
from app.security import require_admin
from app.services import learning
from app.services.audit import audit
from app.services.llm import LLMError, LLMUnavailable

router = APIRouter(dependencies=[Depends(require_admin)])
VERDICTS = {"aprovada", "parcialmente_aprovada", "reprovada", "nao_avaliada"}


def _report_or_404(db: Session, report_id: int) -> IntelligenceReport:
    rep = db.get(IntelligenceReport, report_id)
    if rep is None:
        raise HTTPException(404, "Relatório não encontrado")
    return rep


def _lab_error(exc: learning.LabError) -> HTTPException:
    return HTTPException(422, str(exc))


class DrawIn(BaseModel):
    mode: Literal["random", "segment", "low_confidence", "high_score", "new_prompt"]
    n: int = Field(default=10, ge=1, le=200)
    segment: str | None = None


class ReviewIn(BaseModel):
    dimensions: dict[str, str] = Field(default_factory=dict)
    overall: str
    feedback: dict[str, Any] = Field(default_factory=dict)
    derived_rule: str | None = Field(default=None, max_length=1000)
    application_context: str | None = Field(default=None, max_length=2000)
    create_example: bool = False

    @field_validator("overall")
    @classmethod
    def _overall(cls, v: str) -> str:
        if v not in learning.REVIEW_TO_STATUS:
            raise ValueError("veredito geral deve ser aprovada, parcialmente_aprovada ou reprovada")
        return v

    @field_validator("dimensions")
    @classmethod
    def _dims(cls, v: dict[str, str]) -> dict[str, str]:
        bad = {d: x for d, x in v.items() if x not in VERDICTS}
        if bad:
            raise ValueError(f"veredito inválido nas dimensões: {sorted(bad)}")
        return v


class RegenerateIn(BaseModel):
    feedback: dict[str, Any] = Field(default_factory=dict)


class RuleIn(BaseModel):
    title: str = Field(min_length=3, max_length=255)
    rule: str = Field(min_length=5, max_length=2000)
    context: str | None = None
    segments: list[str] = Field(default_factory=list)
    status: Literal["sugerida", "ativa", "inativa"] = "ativa"


class RulePatch(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    rule: str | None = Field(default=None, min_length=5, max_length=2000)
    context: str | None = None
    segments: list[str] | None = None
    status: Literal["sugerida", "ativa", "inativa"] | None = None


class ExamplePatch(BaseModel):
    active: bool


def _rule_out(r: StrategyRule) -> dict[str, Any]:
    return {"id": r.id, "title": r.title, "rule": r.rule, "context": r.context, "segments": r.segments,
            "status": r.status, "origin": r.origin, "origin_review_id": r.origin_review_id,
            "approved_by": str(r.approved_by) if r.approved_by else None, "approved_at": r.approved_at}


def _example_out(e) -> dict[str, Any]:
    return {"id": e.id, "review_id": e.review_id, "kind": e.kind, "segment": e.segment, "dimension": e.dimension,
            "situation": e.situation, "bad_output": e.bad_output, "good_output": e.good_output,
            "rationale": e.rationale, "active": e.active, "created_at": e.created_at}


# ----------------------------------------------------------------- amostras
@router.get("/lab/samples")
def list_samples(status: str | None = None, reason: str | None = None, segment: str | None = None,
                 db: Session = Depends(get_db)):
    return learning.list_samples(db, status=status, reason=reason, segment=segment)


@router.post("/lab/samples/draw")
def draw(body: DrawIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    try:
        rows = learning.draw_sample(db, body.mode, body.n, body.segment)
    except learning.LabError as exc:
        raise _lab_error(exc) from None
    audit(db, "lab.sample.draw", actor_id=user.id, mode=body.mode, n=len(rows))
    db.commit()
    return {"drawn": len(rows), "report_ids": [r.id for r in rows]}


# ----------------------------------------------------------------- revisão
@router.post("/lab/reports/{report_id}/review")
def review_report(report_id: int, body: ReviewIn, db: Session = Depends(get_db),
                  user: User = Depends(require_admin)):
    report = _report_or_404(db, report_id)
    try:
        result = learning.review(db, report, overall=body.overall, dimensions=body.dimensions,
                                 feedback=body.feedback, derived_rule=body.derived_rule,
                                 application_context=body.application_context,
                                 create_example=body.create_example, reviewer=user)
    except learning.LabError as exc:
        db.rollback()
        raise _lab_error(exc) from None
    db.commit()
    return result


@router.post("/lab/reports/{report_id}/regenerate", status_code=202)
def regenerate(report_id: int, body: RegenerateIn, db: Session = Depends(get_db),
               user: User = Depends(require_admin)):
    """Enfileira nova versão com as correções (executa no worker, sob o limiter de cota)."""
    report = _report_or_404(db, report_id)
    company = db.get(Company, report.company_id)
    if company is None:
        raise HTTPException(404, "Empresa não encontrada")
    task = queue.enqueue(db, company.id, Stage.intelligence, priority=company.processing_priority,
                         requested_by=user.email, max_attempts=3)
    task.payload = {"corrections": body.feedback, "parent_report_id": report.id}
    audit(db, "lab.regenerate", actor_id=user.id, entity="intelligence_report", entity_id=report.id)
    db.commit()
    return {"task_id": task.id, "status": task.status, "parent_report_id": report.id}


@router.get("/lab/reports/{report_id}")
def get_report(report_id: int, db: Session = Depends(get_db)):
    """Relatório específico (qualquer versão), para a tela de avaliação."""
    report = _report_or_404(db, report_id)
    company = db.get(Company, report.company_id)
    out = report_out(report)
    out.update({"company_id": str(report.company_id), "company_name": company.name if company else None})
    return out


@router.get("/lab/reports/{report_a}/compare/{report_b}")
def compare(report_a: int, report_b: int, db: Session = Depends(get_db)):
    return learning.compare(_report_or_404(db, report_a), _report_or_404(db, report_b))


@router.get("/lab/metrics")
def metrics(db: Session = Depends(get_db)):
    return learning.metrics(db)


# ----------------------------------------------------------------- regras
@router.get("/lab/rules")
def list_rules(status: str | None = None, db: Session = Depends(get_db)):
    return [_rule_out(r) for r in learning.list_rules(db, status)]


@router.post("/lab/rules")
def create_rule(body: RuleIn, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r = learning.create_rule(db, title=body.title, rule=body.rule, context=body.context, segments=body.segments,
                             status=body.status, user=user)
    db.commit()
    return _rule_out(r)


@router.patch("/lab/rules/{rule_id}")
def patch_rule(rule_id: int, body: RulePatch, db: Session = Depends(get_db), user: User = Depends(require_admin)):
    r = db.get(StrategyRule, rule_id)
    if r is None:
        raise HTTPException(404, "Regra não encontrada")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    learning.update_rule(db, r, changes, user)
    db.commit()
    return _rule_out(r)


@router.post("/lab/rules/suggest")
def suggest_rules(db: Session = Depends(get_db), user: User = Depends(require_admin)):
    try:
        created = learning.suggest_rules(db, user)
    except learning.LabError as exc:
        db.rollback()
        raise _lab_error(exc) from None
    except LLMUnavailable:
        db.rollback()
        raise HTTPException(503, "IA (Groq) não configurada") from None
    except LLMError as exc:
        db.rollback()
        raise HTTPException(503, f"IA indisponível: {exc}") from None
    db.commit()
    return [_rule_out(r) for r in created]


# ----------------------------------------------------------------- exemplos
@router.get("/lab/examples")
def list_examples(active: bool | None = None, db: Session = Depends(get_db)):
    return [_example_out(e) for e in learning.list_examples(db, active)]


@router.patch("/lab/examples/{example_id}")
def patch_example(example_id: int, body: ExamplePatch, db: Session = Depends(get_db),
                  user: User = Depends(require_admin)):
    from app.models import LearningExample

    ex = db.get(LearningExample, example_id)
    if ex is None:
        raise HTTPException(404, "Exemplo não encontrado")
    ex.active = body.active
    audit(db, "lab.example.update", actor_id=user.id, entity="learning_example", entity_id=ex.id,
          active=body.active)
    db.commit()
    return _example_out(ex)

