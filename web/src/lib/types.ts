/* Tipos espelhando as respostas REAIS do backend (FastAPI). Conferidos contra /api/openapi.json e
 * contra as respostas de produção. Campos que o backend devolve como objeto aberto ficam opcionais. */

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
export type BusinessModel = "B2B" | "B2C" | "B2B2C";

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

/** Estágios do pipeline (ordem do backend). */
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

/** Veredito de uma dimensão ou da revisão geral (lab). */
export type ReviewVerdict = "aprovada" | "parcialmente_aprovada" | "reprovada" | "nao_avaliada";
/** review_status do relatório: "nao_revisada" até alguém revisar no laboratório. */
export type ReportReviewStatus = ReviewVerdict | "nao_revisada";

export type DuplicateStatus = "pendente" | "mesclada" | "distinta";

export type Origin =
  | "indicacao"
  | "networking"
  | "evento"
  | "pesquisa_manual"
  | "relacionamento"
  | "conhecimento_previo"
  | "outro";

/** Etapas de informação exibidas como chips na tabela e no dossiê. */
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
  last_login_at?: string | null;
}

/** Estado de uma etapa do pipeline (`stage_states[etapa]`). */
export interface StageStateInfo {
  at: string | null;
  state: StageState;
  message: string | null;
}

/** Linha da lista de empresas (GET /api/companies). */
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
  completeness: number; // fração 0..1
  confidence: Confidence | null;
  priority: Priority | null;
  priority_is_final: boolean;
  processing_priority: number;
  manual_priority: boolean;
  processing_status: ProcessingStatus;
  qualification_status: QualificationStatus;
  stage_states?: Partial<Record<Stage, StageStateInfo>>;
  has_manual_info?: boolean;
  techs_detected?: string[];
  updated_at: string | null;
}

export interface Evidence {
  id: number;
  stage: Stage;
  field: string;
  value: unknown;
  source_type: string; // brasilapi|site|busca|manual|planilha|google_ads|ia
  source_url: string | null;
  method: string | null;
  confidence: number; // 0..1
  collected_at: string | null;
  superseded?: boolean;
}

export interface ManualInformation {
  id: number;
  category: string; // faturamento|ticket|equipe|midia|contexto|dor|expansao|crm|outro
  content: string;
  kind: ManualInfoKind;
  source: string | null;
  info_date: string | null;
  confidence: Confidence;
  evidence_url: string | null;
  classification: ContentClassification;
  external_use_allowed: boolean;
  ai_use_allowed: boolean;
  structured?: Record<string, unknown>;
  is_verified: boolean;
  active: boolean;
  created_at: string | null;
}

export interface Technology {
  tech_key: string;
  name: string;
  category: string;
  status: TechStatus;
  evidence: string | null;
  page_url: string | null;
  method: string | null;
  confidence: number | null;
}

export interface Signal {
  kind: "noticia" | "vaga";
  category: string | null;
  title: string;
  summary: string | null;
  url: string | null;
  source: string | null;
  location: string | null;
  published_at: string | null;
  relevance: number | null;
}

export interface SearchDemand {
  keyword: string;
  avg_monthly_searches: number | null;
  range_low: number | null;
  range_high: number | null;
  competition: string | null;
  low_bid: number | null;
  high_bid: number | null;
  intent: string | null;
}

export interface CaseMetricView {
  name?: string | null;
  value?: unknown;
  change?: unknown;
  [key: string]: unknown;
}

export interface CaseMatch {
  case_id: number;
  public_name: string | null;
  score: number;
  reason: string | null;
  limitations: string | null;
  metrics?: CaseMetricView[];
}

export interface CnpjCandidate {
  id: number;
  cnpj: string;
  legal_name: string | null;
  confidence: number;
  found_in?: string[];
  status: string; // pendente|aceito|rejeitado
}

/** `profile` do dossiê: blocos abertos gerados pelas regras determinísticas. */
export interface CompanyProfile {
  cadastral?: Record<string, unknown>;
  financial?: {
    status?: FinancialStatus;
    reasons?: string[];
    min_monthly_revenue?: number | null;
    manual_revenue?: unknown;
    revenue_confirmed?: boolean;
    [key: string]: unknown;
  };
  ticket?: {
    potential?: TicketPotential;
    reasons?: string[];
    prices?: { texto?: string; valor?: number; pagina?: string; trecho?: string }[];
    [key: string]: unknown;
  };
  marketing?: {
    level?: number | null;
    points?: number | null;
    reasons?: string[];
    seo?: { score?: number; checks?: Record<string, boolean>; detalhes?: Record<string, unknown> };
    ctas?: string[];
    [key: string]: unknown;
  };
  business?: Record<string, unknown>;
}

export interface ScoreCriterion {
  peso: number;
  fracao: number;
  motivo: string | null;
  pontos: number;
  avaliado: boolean;
}

/** `score_breakdown` do dossiê (fórmula ponderada). */
export interface ScoreBreakdown {
  criterios: Record<string, ScoreCriterion>;
  peso_total: number;
  peso_avaliado?: number;
  max_possible?: number;
  prioridade?: { valor: Priority | null; motivo: string | null; definitiva: boolean };
}

export interface CompanyDetail extends CompanyRow {
  origin: Origin | null;
  origin_detail: string | null;
  notes: string | null;
  phone: string | null;
  profile: CompanyProfile;
  score_breakdown: ScoreBreakdown | null;
  identifiers: { kind: string; value: string; is_primary?: boolean; source?: string | null }[];
  contacts: { name: string | null; role: string | null; email?: string | null; phone?: string | null; source?: string | null }[];
  addresses: { street?: string | null; number?: string | null; district?: string | null; city?: string | null; state?: string | null; zip?: string | null; source?: string | null }[];
  technologies: Technology[];
  signals: Signal[];
  search_demand: SearchDemand[];
  pages: { url: string; page_type: string | null; title: string | null }[];
  evidence: Evidence[];
  manual_info: ManualInformation[];
  case_matches: CaseMatch[];
  cnpj_candidates: CnpjCandidate[];
  current_report_id: number | null;
}

/** Corpo de POST /api/companies (CompanyCreateIn). */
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
  notes?: string;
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
  sheets?: string[] | null;
  preview_rows: Record<string, string | number | null>[];
  suggested_mapping: Record<string, string | null>;
  /** Chaves dos campos do sistema (ex.: "name", "cnpj"). */
  fields: string[];
}

export interface ImportConfirmResult {
  imported: number;
  matched_existing: number;
  duplicates_flagged: number;
  invalid: number;
}

export interface ImportRow {
  row_number: number;
  status: string;
  errors?: string[];
  company_id?: string | null;
}

export interface ImportBatch {
  id: string;
  filename: string;
  file_type: string;
  sheet_name?: string | null;
  origin_label: string | null;
  status: string;
  total_rows: number;
  imported_rows: number;
  duplicate_rows: number;
  invalid_rows: number;
  created_at: string | null;
  rows?: ImportRow[];
}

export interface CompanySummary {
  id: string;
  name: string;
  cnpj: string | null;
  domain: string | null;
  city: string | null;
  state: string | null;
  processing_status: ProcessingStatus | null;
}

export interface DuplicateCandidate {
  id: number;
  similarity: number;
  reasons: string[];
  status: DuplicateStatus | string;
  company_a: CompanySummary;
  company_b: CompanySummary;
  created_at: string | null;
}

/** Conteúdo gerado pelo LLM no estágio de inteligência (schemas/intelligence.py). */
export interface IntelligenceContent {
  company_summary?: string;
  business_model?: string;
  commercial_profile?: string;
  prioritization_reason?: string;
  key_evidence?: { fact: string; source: string }[];
  primary_opportunity?: { title?: string; rationale?: string; evidence_refs?: string[] } | null;
  secondary_opportunities?: { title?: string; rationale?: string; evidence_refs?: string[] }[];
  hypotheses?: { hypothesis: string; based_on: string; how_to_validate: string }[];
  quantitative_data?: { label: string; value: string; source: string }[];
  recommended_cases?: { case_code: string; why: string; how_to_use: string; limitations: string }[];
  applicable_solutions?: { solution: string; why: string }[];
  commercial_arguments?: string[];
  validation_questions?: string[];
  opening_direction?: string;
  suggested_opening?: string;
  unknown_information?: string[];
  restrictions?: string[];
  confidence?: Confidence;
  sources?: string[];
}

/** GET /api/companies/{id}/intelligence (e o item de lab/samples com report_id). */
export interface IntelligenceReport {
  report_id: number;
  version: number;
  is_current: boolean;
  review_status: ReportReviewStatus;
  model: string | null;
  prompt_version: string | null;
  knowledge_version: string | null;
  tokens_in: number | null;
  tokens_out: number | null;
  in_sample: boolean;
  sample_reason: string | null;
  parent_report_id: number | null;
  created_at: string | null;
  created_by: string | null;
  content: IntelligenceContent;
}

/** GET /api/companies/{id}/intelligence/versions (sem conteúdo). */
export interface IntelligenceVersion {
  report_id: number;
  version: number;
  is_current: boolean;
  review_status: ReportReviewStatus;
  model: string | null;
  prompt_version: string | null;
  created_at: string | null;
  parent_report_id: number | null;
}

export interface TaskRow {
  id: number;
  company_id: string | null;
  company_name: string | null;
  stage: Stage;
  status: TaskStatus;
  priority: number;
  attempts: number;
  max_attempts: number;
  run_after: string | null;
  locked_by: string | null;
  last_error: string | null;
  finished_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

/** GET /api/processing/usage — `consumo` por dia/provedor/modelo. */
export interface UsageRow {
  dia: string;
  provedor: string;
  modelo: string | null;
  chamadas: number;
  tokens_in: number;
  tokens_out: number;
  erros_429: number;
  cache: number;
}

export interface LimiterState {
  key: string;
  blocked_until: string | null;
  remaining_requests: number | null;
  remaining_tokens: number | null;
  learned_daily_tokens: number | null;
  details?: Record<string, unknown>;
  updated_at: string | null;
}

export interface ProcessingUsage {
  periodo_dias: number;
  consumo: UsageRow[];
  limiters: LimiterState[];
}

/** GET /api/processing/overview. */
export interface ProcessingOverview {
  paused: boolean;
  tasks_by_status: Partial<Record<TaskStatus, number>>;
  tasks_by_stage: Partial<Record<Stage, Partial<Record<TaskStatus, number>>>>;
  companies_by_processing_status: Partial<Record<ProcessingStatus, number>>;
  companies_by_qualification_status: Partial<Record<QualificationStatus, number>>;
  waiting_quota: number;
  ready_today: number;
  daily_ready_target: number;
  statuses?: Record<string, string[]>;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  slug: string;
  category: string;
  classification: ContentClassification;
  source_url: string | null;
  collected_at: string | null;
  file_type: string;
  current_version: number;
  active: boolean;
  tags: string[];
  chunks: number;
  updated_at: string | null;
}

/** GET /api/knowledge/documents/{id}: documento com conteúdo atual e versões. */
export interface KnowledgeDocumentDetail extends KnowledgeDocument {
  content: string | null;
  versions: { version: number; original_filename: string | null; sha256: string | null; created_at: string | null }[];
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
  id: number;
  version: number;
  content: string;
  notes: string | null;
  created_at?: string | null;
  active?: boolean;
}

export interface CaseMetricDetail {
  metric_code: string;
  category: string | null;
  name: string;
  definition: string | null;
  unit: string | null;
  initial_value: number | null;
  final_value: number | null;
  initial_period: string | null;
  final_period: string | null;
  abs_change: number | null;
  pct_change: number | null;
  pp_change: number | null;
  evidence_url: string | null;
  text: string | null;
  validation_status?: string | null;
  validation_errors?: unknown;
  calc_notes?: string | null;
  disclosure_authorized?: boolean;
  source?: string | null;
  notes?: string | null;
}

/** GET /api/cases e /api/cases/{id}. Campos administrativos só vêm para admin. */
export interface CaseRow {
  id: number;
  case_code: string | null;
  public_name: string;
  segment: string | null;
  subsegment: string | null;
  business_model: string | null;
  products: unknown;
  region: string | null;
  v4_solutions: unknown;
  channels: unknown;
  period: string | null;
  executive_summary: string | null;
  commercial_argument: string | null;
  evidence_url: string | null;
  metrics: CaseMetricDetail[];
  // admin
  client_name?: string | null;
  website?: string | null;
  status?: string | null;
  is_fictitious?: boolean;
  disclosure_authorized?: boolean;
  owner?: string | null;
  validation_errors?: unknown;
  main_problem?: string | null;
  bottleneck?: string | null;
  objective?: string | null;
  strategy?: string | null;
  avg_ticket?: string | null;
  sales_cycle?: string | null;
  target_audience?: string | null;
  initial_scenario?: string | null;
  sheet_updated_at?: string | null;
  updated_at?: string | null;
}

export interface CasesSource {
  type: "link" | "service_account" | "nenhuma";
  link?: string;
  spreadsheet_id?: string;
  last_run: (CaseSyncRun & { finished_at: string | null }) | null;
}

export interface CaseSyncRun {
  id: number;
  started_at?: string | null;
  finished_at?: string | null;
  status: "ok" | "com_erros" | "falha" | "nao_configurado" | "running" | string;
  stats: Record<string, unknown> | null;
  errors: unknown;
  triggered_by?: string | null;
}

/** GET /api/lab/samples — uma linha por relatório amostrado. */
export interface SampleRow {
  report_id: number;
  company_id: string;
  company_name: string;
  version: number;
  segment: string | null;
  confidence: Confidence | null;
  score: number | null;
  sample_reason: string;
  review_status: ReportReviewStatus;
  prompt_version: string | null;
  created_at: string | null;
}

/** GET /api/lab/reports/{id}/compare/{id2}. */
export interface LabCompare {
  a: { report_id: number; version: number };
  b: { report_id: number; version: number };
  changed_fields: number;
  fields: Record<
    string,
    {
      tipo: "lista" | "objeto" | "texto";
      status: "igual" | "alterado";
      adicionados?: unknown[];
      removidos?: unknown[];
      a?: unknown;
      b?: unknown;
    }
  >;
}

export interface LabMetrics {
  total_revisoes: number;
  taxa_aprovacao: number | null;
  por_dimensao: Record<string, { verdicts: Record<string, number>; taxa_aprovada: number | null }>;
  por_segmento: Record<string, { total: number; taxa_aprovacao: number }>;
  por_versao_prompt: Record<string, { total: number; taxa_aprovacao: number }>;
  motivos_recorrentes: { motivo: string; ocorrencias: number }[];
  aviso: string | null;
}

export type RuleStatus = "sugerida" | "ativa" | "inativa";

export interface StrategicRule {
  id: number;
  title: string;
  rule: string;
  context: string | null;
  segments: string[];
  status: RuleStatus;
  origin: string | null;
  origin_review_id: number | null;
  approved_by: string | null;
  approved_at: string | null;
}

export interface SegmentReference {
  id: number;
  segment: string;
  subsegment: string | null;
  business_model: BusinessModel | null;
  keywords: string[];
  cnae_prefixes: string[];
  ticket_potential: Exclude<TicketPotential, "indeterminado">;
  ticket_min: number | null;
  ticket_max: number | null;
  characteristics: string | null;
  arguments: string | null;
  solutions: string | null;
  source: string | null;
  active: boolean;
}

/** GET /api/settings — mapa plano {chave: valor}. Metadados ficam em components/admin/shared.tsx. */
export type SettingsMap = Record<string, unknown>;

export interface ApiCredential {
  id: string;
  name: string;
  key_prefix: string;
  scopes: string[];
  is_active: boolean;
  rate_limit_per_minute: number;
  last_used_at: string | null;
  revoked_at: string | null;
  created_at: string;
}

export interface AuditEntry {
  id: number;
  at: string;
  actor_type: string;
  actor_id: string | null;
  action: string;
  entity: string | null;
  entity_id: string | null;
  details: Record<string, unknown> | null;
}

/** GET /api/dashboard (chaves em português, como no backend). */
export interface DashboardData {
  empresas: { importadas: number; elegiveis: number; desqualificadas: number };
  prontas: { total: number; hoje: number; meta_diaria: number; percentual_da_meta: number | null };
  em_processamento: number;
  prioridade: Record<string, number>;
  segmentos_top10: { segmento: string; empresas: number }[];
  consumo_hoje: { provedor: string; modelo: string; requisicoes: number; tokens_in: number; tokens_out: number }[];
  limites_ia: { chave: string; bloqueado_ate: string | null; restante_requisicoes: number | null; restante_tokens: number | null; limite_diario_aprendido: number | null }[];
  falhas_24h: { total: number; recentes: { estagio: string; erro: string; em: string }[] };
  tempo_medio_processamento_s: number | null;
  laboratorio: { taxa_aprovacao: number | null; total_revisoes: number; aviso: string | null };
}

export interface ExternalContext {
  schema_version: "1.0";
  company_id: string;
  [key: string]: unknown;
}

/** GET /api/companies/{id}/history */
export interface CompanyHistory {
  status: { field: string; old_value: string | null; new_value: string | null; reason: string | null; actor: string | null; at: string | null }[];
  score: { score: number | null; completeness: number | null; priority: Priority | null; breakdown?: unknown; weights_version?: string | null; reason: string | null; at: string | null }[];
}

/** POST /api/admin/api-credentials — a chave em texto aparece só nesta resposta. */
export interface CreatedCredential {
  id: string;
  api_key: string;
  warning: string;
}

/** Linha de integração derivada de /api/processing/usage e /api/settings. */
export interface IntegrationStatus {
  id: string;
  name: string;
  description: string;
  state: "ativa" | "sem_dados" | "desligada" | "sem_credencial" | "com_erro";
  detail: string;
  last_success_at: string | null;
}

/** GET /api/lab/reports/{id} (rota nova): mesmo formato de GET /companies/{id}/intelligence. */
export type LabReport = IntelligenceReport & { company_id: string; company_name: string };
