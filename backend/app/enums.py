"""Enums de domínio. Valores em snake_case português (persistidos como VARCHAR)."""
from enum import StrEnum


class Role(StrEnum):
    admin = "admin"
    operador = "operador"


class FinancialStatus(StrEnum):
    elegivel_confirmado = "elegivel_confirmado"
    provavelmente_elegivel = "provavelmente_elegivel"
    indeterminado = "indeterminado"
    provavelmente_inelegivel = "provavelmente_inelegivel"
    inelegivel_confirmado = "inelegivel_confirmado"


class TicketPotential(StrEnum):
    muito_alto = "muito_alto"
    alto = "alto"
    medio = "medio"
    baixo = "baixo"
    indeterminado = "indeterminado"


class Priority(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"


class Confidence(StrEnum):
    alta = "alta"
    media = "media"
    baixa = "baixa"


class QualificationStatus(StrEnum):
    pendente = "pendente"
    em_qualificacao = "em_qualificacao"
    qualificada = "qualificada"
    suspensa = "suspensa"  # provavelmente inelegível (revisão)
    desqualificada = "desqualificada"


class ProcessingStatus(StrEnum):
    importada = "importada"
    normalizada = "normalizada"
    identificacao_pendente = "identificacao_pendente"
    em_fila = "em_fila"
    processando = "processando"
    aguardando_cota = "aguardando_cota"
    analise_parcial = "analise_parcial"
    pronta = "pronta"
    em_revisao = "em_revisao"
    reprovada = "reprovada"
    reprocessamento = "reprocessamento"
    falha_recuperavel = "falha_recuperavel"
    falha_definitiva = "falha_definitiva"


class Stage(StrEnum):
    """Estágios do pipeline progressivo (ordem importa)."""
    identify = "identify"
    qualify_financial = "qualify_financial"
    ticket = "ticket"
    website = "website"
    signals = "signals"
    demand = "demand"
    match_cases = "match_cases"
    intelligence = "intelligence"
    score = "score"


STAGE_ORDER: list[Stage] = [
    Stage.identify,
    Stage.qualify_financial,
    Stage.ticket,
    Stage.website,
    Stage.signals,
    Stage.demand,
    Stage.match_cases,
    Stage.intelligence,
]


class StageState(StrEnum):
    pendente = "pendente"
    concluida = "concluida"
    falha = "falha"
    ignorada = "ignorada"  # não aplicável (ex.: sem site)
    indisponivel = "indisponivel"  # integração desligada


class TaskStatus(StrEnum):
    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"  # falha definitiva
    waiting_quota = "waiting_quota"
    cancelled = "cancelled"


class TechStatus(StrEnum):
    detectada = "detectada"
    nao_detectada = "nao_detectada"
    inconclusiva = "inconclusiva"
    nao_analisada = "nao_analisada"


class ContentClassification(StrEnum):
    interno = "interno"
    confidencial = "confidencial"
    autorizado_comercial = "autorizado_comercial"
    publico = "publico"


class ManualInfoKind(StrEnum):
    confirmada = "confirmada"
    estimativa = "estimativa"
    relato = "relato"
    hipotese = "hipotese"


class ReviewVerdict(StrEnum):
    aprovada = "aprovada"
    parcialmente_aprovada = "parcialmente_aprovada"
    reprovada = "reprovada"
    nao_avaliada = "nao_avaliada"


class DuplicateStatus(StrEnum):
    pendente = "pendente"
    mesclada = "mesclada"
    distinta = "distinta"
