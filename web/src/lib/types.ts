/* Tipos espelhando o contrato de docs/API.md. Mudar aqui só junto com o backend. */

export type Role = "admin" | "operador";

export type FinancialStatus =
  | "elegivel_confirmado"
  | "provavelmente_elegivel"
  | "indeterminado"
  | "provavelmente_inelegivel"
  | "inelegivel_confirmado";

export type TicketPotential = "muito_alto" | "alto" | "medio" | "baixo" | "indeterminado";
export type Priority = "A" | "B" | "C" | "D";
export type Confidence = "alta" | "media" | "baixa";

export type QualificationStatus =
  | "pendente"
  | "em_qualificacao"
  | "qualificada"
  | "suspensa"
  | "desqualificada";

export type ProcessingStatus =
  | "importada"
  | "normalizada"
  | "identificacao_pendente"
  | "em_fila"
  | "processando"
  | "aguardando_cota"
  | "analise_parcial"
  | "pronta"
  | "em_revisao"
  | "reprovada"
  | "reprocessamento"
  | "falha_recuperavel"
  | "falha_definitiva";

export type Stage =
  | "identify"
  | "qualify_financial"
  | "ticket"
  | "website"
  | "signals"
  | "demand"
  | "match_cases"
  | "intelligence"
  | "score";

export type StageState = "pendente" | "concluida" | "falha" | "ignorada" | "indisponivel";

export type TaskStatus = "queued" | "running" | "done" | "failed" | "waiting_quota" | "cancelled";

export type TechStatus = "detectada" | "nao_detectada" | "inconclusiva" | "nao_analisada";

export type ContentClassification = "interno" | "confidencial" | "autorizado_comercial" | "publico";

export type ManualInfoKind = "confirmada" | "estimativa" | "relato" | "hipotese";

export type ReviewVerdict = "aprovada" | "parcialmente_aprovada" | "reprovada" | "nao_avaliada";

export type DuplicateStatus = "pendente" | "mesclada" | "distinta";

export type Origin =
  | "indicacao"
  | "networking"
  | "evento"
  | "pesquisa_manual"
  | "relacionamento"
  | "conhecimento_previo"
  | "outro";

/** Estágios/etapas de informação exibidos como chips no dossiê e na tabela. */
export type InfoStage = "cnpj" | "site" | "tags" | "demanda" | "noticias" | "vagas" | "cases" | "manual";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface User {
  id: string;
  email: string;
  name: string;
  role: Role;
  can_import: boolean;
  is_active: boolean;
}

export interface CompanyRow {
  id: string;
  name: string;
  legal_name: string | null;
  cnpj: string | null;
  domain: string | null;
  website: string | null;
  segment: string | null;
  subsegment: string | null;
  city: string | null;
  state: string | null;
  business_model: string | null;
  financial_status: FinancialStatus;
  revenue_confirmed: boolean;
  ticket_potential: TicketPotential;
  marketing_maturity: number | null; // 0..4
  primary_opportunity: string | null;
  cases_available: number;
  score: number | null;
  completeness: number; // 0..100
  confidence: Confidence;
  priority: Priority | null;
  priority_is_final: boolean;
  processing_priority: number;
  manual_priority: Priority | null;
  processing_status: ProcessingStatus;
  qualification_status: QualificationStatus;
  stage_states: Partial<Record<InfoStage, StageState>>;
  has_manual_info: boolean;
  techs_detected: string[];
  updated_at: string;
}

export interface Evidence {
  id: number;
  stage: Stage;
  field: string;
  value: unknown;
  source_type: string; // brasilapi|site|busca|manual|planilha|google_ads|ia
  source_url: string | null;
  method: string | null;
  excerpt: string | null;
  confidence: number; // 0..1
  is_public: boolean;
  collected_at: string;
}

export interface ManualInformation {
  id: number;
  category: string; // faturamento|ticket|equipe|midia|contexto|dor|expansao|outro
  content: string;
  kind: ManualInfoKind;
  source: string | null;
  info_date: string | null;
  confidence: Confidence;
  evidence_url: string | null;
  classification: ContentClassification;
  external_use_allowed: boolean;
  ai_use_allowed: boolean;
  structured: Record<string, unknown>;
  is_verified: boolean;
  created_at: string;
}

export interface Technology {
  tech_key: string;
  label: string;
  status: TechStatus;
  evidence: string | null;
  method: string | null;
  page_url: string | null;
}

export interface SearchDemand {
  keyword: string;
  avg_monthly_searches: number | null;
  range_low: number | null;
  range_high: number | null;
  competition: "baixa" | "media" | "alta" | null;
  low_bid: number | null;
  high_bid: number | null;
  intent: "informacional" | "comercial" | "transacional" | "navegacional" | null;
}

export interface CaseMetric {
  name: string;
  value: string; // já formatado no backend
  change?: string | null;
}

export interface CaseMatch {
  case_id: number;
  public_name: string;
  score: number;
  reason: string;
  limitations: string | null;
  metrics: CaseMetric[];
}

export interface CnpjCandidate {
  id: number;
  cnpj: string;
  legal_name: string | null;
  trade_name: string | null;
  city: string | null;
  state: string | null;
  match_reason: string;
  status: "pendente" | "aceito" | "rejeitado";
}

export interface CompanyDetail extends CompanyRow {
  origin: Origin | null;
  origin_detail: string | null;
  notes: string | null;
  phone: string | null;
  profile: {
    cadastral: Record<string, string | number | boolean | null>;
    financial: {
      status: FinancialStatus;
      reasons: string[];
      monthly_revenue_min?: number | null;
      monthly_revenue_max?: number | null;
      revenue_source?: string | null;
    };
    ticket: { potential: TicketPotential; reasons: string[] };
    marketing: { maturity: number | null; reasons: string[]; pagespeed_score?: number | null; seo_notes?: string[] };
    business: {
      products?: string[];
      audience?: string[];
      regions?: string[];
      structure?: string[];
      business_model?: string | null;
    };
  };
  score_breakdown: { component: string; points: number; max: number; note?: string }[];
  identifiers: { kind: string; value: string }[];
  contacts: { name: string | null; role: string | null; channel: string | null }[];
  addresses: { text: string; kind: string | null }[];
  technologies: Technology[];
  signals: { type: "noticia" | "vaga"; title: string; date: string | null; source: string; url: string | null }[];
  search_demand: SearchDemand[];
  pages: { url: string; page_type: string; title: string | null }[];
  evidence: Evidence[];
  manual_info: ManualInformation[];
  case_matches: CaseMatch[];
  cnpj_candidates: CnpjCandidate[];
  current_report_id: string | null;
}

export interface CompanyCreate {
  name: string;
  legal_name?: string;
  cnpj?: string;
  website?: string;
  phone?: string;
  city?: string;
  state?: string;
  segment?: string;
  origin?: Origin;
  origin_detail?: string;
  contact_name?: string;
  contact_role?: string;
  notes?: string;
  revenue_known?: string;
  revenue_range?: string;
  average_ticket?: string;
  referral_context?: string;
  start_enrichment: boolean;
  force?: boolean;
}

export interface DuplicateConflict {
  detail: string;
  duplicate_of: { id: string; name: string; cnpj: string | null; domain: string | null };
}

export interface LocalSearchHit {
  id: string;
  name: string;
  cnpj: string | null;
  website: string | null;
  city: string | null;
  state: string | null;
  priority: Priority | null;
  processing_status: ProcessingStatus;
}

export interface ImportUploadResult {
  batch_id: string;
  headers: string[];
  sheets?: string[];
  preview_rows: Record<string, string | number | null>[];
  suggested_mapping: Record<string, string | null>;
  fields: { key: string; label: string }[];
}

export interface ImportConfirmResult {
  imported: number;
  matched_existing: number;
  duplicates_flagged: number;
  invalid: number;
}

export interface ImportBatch {
  id: string;
  file_name: string;
  origin_label: string | null;
  created_at: string;
  status: "processado" | "processando" | "erro";
  imported: number;
  matched_existing: number;
  duplicates_flagged: number;
  invalid: number;
  rows?: { line: number; status: "importada" | "vinculada" | "duplicada" | "invalida"; message: string | null }[];
}

export interface DuplicateCandidate {
  id: string;
  score: number;
  reason: string;
  status: DuplicateStatus;
  a: { id: string; name: string; cnpj: string | null; domain: string | null; city: string | null };
  b: { id: string; name: string; cnpj: string | null; domain: string | null; city: string | null };
}

export interface IntelligenceOutput {
  summary: string;
  hypotheses: { text: string; basis: string; confidence: Confidence }[];
  arguments: { text: string; basis: string }[];
  solutions: { name: string; reason: string }[];
  validation_questions: string[];
  opening: string;
  suggested_message: string;
  unknowns: string[];
  restrictions: string[];
  sources: { label: string; url: string | null }[];
}

export interface IntelligenceReport {
  id: string;
  version: number;
  model: string;
  generated_at: string;
  review_status: ReviewVerdict;
  review_failed_reason: string | null;
  output: IntelligenceOutput;
}

export interface TaskRow {
  id: string;
  company_id: string;
  company_name: string;
  stage: Stage;
  status: TaskStatus;
  attempts: number;
  provider: string | null;
  model: string | null;
  last_error: string | null;
  updated_at: string;
}

export interface UsageRow {
  day: string;
  provider: string;
  model: string;
  calls: number;
  tokens_in: number;
  tokens_out: number;
  cost_brl: number;
}

export interface ProcessingUsage {
  rows: UsageRow[];
  limits: {
    provider: string;
    model: string;
    window: "dia" | "minuto";
    used: number;
    limit: number;
  }[];
  rate_limiter: { provider: string; state: "ok" | "limitado" | "pausado"; retry_at: string | null }[];
}

export interface ProcessingOverview {
  paused: boolean;
  tasks_by_status: Record<TaskStatus, number>;
  stages_by_status: Partial<Record<Stage, Record<StageState, number>>>;
  ready_today: number;
  daily_goal: number;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  category: string;
  classification: ContentClassification;
  active: boolean;
  version: number;
  chunks: number;
  updated_at: string;
  content?: string;
  versions?: { version: number; created_at: string; created_by: string; note: string | null }[];
}

export interface KnowledgeHit {
  chunk_id: number;
  document_id: string;
  title: string;
  heading: string | null;
  text: string;
  rank: number;
}

export interface InstructionVersion {
  version: number;
  created_at: string;
  created_by: string;
  active: boolean;
  content: string;
}

export interface CaseRow {
  id: number;
  public_name: string;
  internal_name?: string; // só admin
  segment: string;
  status: "validado" | "pendente" | "rascunho";
  authorization: "autorizado" | "nao_autorizado" | "pendente";
  active: boolean;
  disclosure_authorized: boolean;
  updated_at: string;
}

export interface CaseDetail extends CaseRow {
  metrics: {
    name: string;
    before: number | null;
    after: number | null;
    unit: string;
    change_abs: number | null;
    change_pct: number | null;
    change_pp: number | null;
    notes: string | null;
  }[];
  limitations: string | null;
}

export interface CaseSyncRun {
  id: number;
  started_at: string;
  finished_at: string | null;
  status: "ok" | "erro" | "executando";
  rows_read: number;
  cases_changed: number;
  message: string | null;
}

export interface SampleRow {
  report_id: string;
  company_id: string;
  company_name: string;
  segment: string | null;
  reason: string;
  status: ReviewVerdict;
  generated_at: string;
  version: number;
}

export interface LabReviewDimensions {
  elegibilidade: ReviewVerdict;
  aderencia_segmento: ReviewVerdict;
  oportunidade: ReviewVerdict;
  argumentos: ReviewVerdict;
  cases: ReviewVerdict;
  abertura: ReviewVerdict;
  tom: ReviewVerdict;
  restricoes: ReviewVerdict;
}

export interface LabMetrics {
  total_reviewed: number;
  sample_warning: boolean;
  by_dimension: { dimension: string; approval_rate: number; reviewed: number }[];
  by_version: { version: number; approval_rate: number; reviewed: number }[];
  recurring_reasons: { reason: string; count: number }[];
}

export interface StrategicRule {
  id: number;
  text: string;
  status: "sugerida" | "ativa" | "inativa";
  source_reports: number;
  created_at: string;
}

export interface SegmentReference {
  id: number;
  segment: string;
  ticket_potential: TicketPotential;
  min_ticket: number | null;
  max_ticket: number | null;
  notes: string | null;
}

export interface Setting {
  key: string;
  value: unknown;
  group: string;
  label: string;
  description?: string;
  type: "number" | "text" | "bool" | "json" | "weights";
}

export interface ApiCredential {
  id: number;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface AuditEntry {
  id: number;
  at: string;
  actor: string;
  action: string;
  target: string | null;
  details: string | null;
}

export interface DashboardData {
  kpis: { label: string; value: number; unit?: string; hint?: string }[];
  by_priority: Record<Priority, number>;
  top_segments: { segment: string; count: number }[];
  tokens_today: { model: string; used: number; limit: number }[];
  ready_today: { done: number; goal: number };
  failures: { stage: Stage; count: number }[];
  approval_rate: number;
}

export interface ExternalContext {
  schema_version: "1.0";
  company: Record<string, unknown>;
}

/** GET /api/companies/{id}/history — status e score ao longo do tempo. */
export interface CompanyHistory {
  status: { at: string; from: ProcessingStatus | null; to: ProcessingStatus; reason: string | null }[];
  score: { at: string; score: number | null; priority: Priority | null; reason: string }[];
}

/** GET /api/lab/reports/{a}/compare/{b} — diferenças entre duas versões do mesmo relatório. */
export interface LabCompare {
  a: { report_id: string; version: number };
  b: { report_id: string; version: number };
  changes: { section: string; before: string | null; after: string | null }[];
}

/** POST /api/admin/api-credentials — a chave em texto aparece só nesta resposta. */
export interface CreatedCredential {
  credential: ApiCredential;
  key: string;
}

/** Linha de integração derivada de /api/processing/usage e /api/settings. */
export interface IntegrationStatus {
  id: string;
  name: string;
  description: string;
  state: "ativa" | "desligada" | "sem_credencial" | "com_erro";
  detail: string;
  last_success_at: string | null;
}

export interface LabReportView {
  report: IntelligenceReport;
  company_name: string;
  segment: string | null;
  reason: string;
}
