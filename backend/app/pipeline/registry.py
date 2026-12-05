"""Registro de handlers de estágio. Cada módulo em app/pipeline/stages/ registra um handler com @stage(...)."""
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.enums import Stage, StageState
from app.models import Company, Task


@dataclass
class StageResult:
    state: StageState = StageState.concluida
    message: str | None = None
    data: dict[str, Any] = field(default_factory=dict)  # resumo gravado em tasks.result


Handler = Callable[[Session, Company, Task], StageResult]
HANDLERS: dict[str, Handler] = {}


def stage(name: Stage) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[name.value] = fn
        return fn
    return deco


def load_all_stages() -> None:
    """Importa todos os módulos de estágio (efeito colateral: registro)."""
    import importlib
    import pkgutil

    import app.pipeline.stages as pkg
    for m in pkgutil.iter_modules(pkg.__path__):
        importlib.import_module(f"{pkg.__name__}.{m.name}")
