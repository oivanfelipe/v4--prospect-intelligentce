/* Tradução centralizada de enums do domínio para pt-BR. */
import type {
  ContentClassification,
  Confidence,
  FinancialStatus,
  ManualInfoKind,
  Origin,
  Priority,
  ProcessingStatus,
  QualificationStatus,
  ReportReviewStatus,
  ReviewVerdict,
  Stage,
  StageState,
  TaskStatus,
  TechStatus,
  TicketPotential,
  InfoStage,
} from "./types";

export const financialStatusLabel: Record<FinancialStatus, string> = {
  elegivel_confirmado: "Elegível confirmado",
  provavelmente_elegivel: "Provável elegível",
  indeterminado: "Indeterminado",
  provavelmente_inelegivel: "Provável inelegível",
  inelegivel_confirmado: "Inelegível confirmado",
};

export const ticketLabel: Record<TicketPotential, string> = {
  muito_alto: "Muito alto",
  alto: "Alto",
  medio: "Médio",
  baixo: "Baixo",
  indeterminado: "—",
};

export const priorityLabel: Record<Priority, string> = {
  A: "Prioridade A",
  B: "Prioridade B",
  C: "Prioridade C",
  D: "Prioridade D",
};

export const confidenceLabel: Record<Confidence, string> = {
  alta: "Alta",
  media: "Média",
  baixa: "Baixa",
};

export const processingStatusLabel: Record<ProcessingStatus, string> = {
  importada: "Importada",
  normalizada: "Normalizada",
  identificacao_pendente: "Identificação pendente",
  em_fila: "Em fila",
  processando: "Processando",
  aguardando_cota: "Aguardando cota",
  analise_parcial: "Análise parcial",
  pronta: "Pronta",
  em_revisao: "Em revisão",
  reprovada: "Reprovada",
  reprocessamento: "Reprocessamento",
  falha_recuperavel: "Falha recuperável",
  falha_definitiva: "Falha definitiva",
};

export const qualificationLabel: Record<QualificationStatus, string> = {
  pendente: "Pendente",
  em_qualificacao: "Em qualificação",
  qualificada: "Qualificada",
  suspensa: "Suspensa para revisão",
  desqualificada: "Desqualificada",
};

export const stageLabel: Record<Stage, string> = {
  identify: "Identificação (CNPJ)",
  qualify_financial: "Qualificação financeira",
  ticket: "Ticket",
  website: "Site",
  signals: "Notícias e vagas",
  demand: "Demanda",
  match_cases: "Cases",
  intelligence: "Inteligência comercial",
  score: "Score",
};

export const stageStateLabel: Record<StageState, string> = {
  pendente: "Pendente",
  concluida: "Concluída",
  falha: "Falha",
  ignorada: "Ignorada",
  indisponivel: "Indisponível",
};

export const infoStageLabel: Record<InfoStage, string> = {
  cnpj: "CNPJ",
  site: "Site",
  tags: "Tags",
  demanda: "Demanda",
  noticias: "Notícias",
  vagas: "Vagas",
  cases: "Cases",
  manual: "Manual",
};

export const taskStatusLabel: Record<TaskStatus, string> = {
  queued: "Na fila",
  running: "Executando",
  done: "Concluída",
  failed: "Falhou",
  waiting_quota: "Aguardando cota",
  cancelled: "Cancelada",
};

export const techStatusLabel: Record<TechStatus, string> = {
  detectada: "Detectada",
  nao_detectada: "Não detectada",
  inconclusiva: "Inconclusiva",
  nao_analisada: "Não analisada",
};

export const reviewVerdictLabel: Record<ReviewVerdict, string> = {
  aprovada: "Aprovada",
  parcialmente_aprovada: "Parcial",
  reprovada: "Reprovada",
  nao_avaliada: "Não avaliada",
};

export const reportReviewLabel: Record<ReportReviewStatus, string> = {
  nao_revisada: "Não revisada",
  aprovada: "Aprovada",
  parcialmente_aprovada: "Parcial",
  reprovada: "Reprovada",
  nao_avaliada: "Não avaliada",
};

export const seoCheckLabel: Record<string, string> = {
  https: "HTTPS",
  title: "Título da página",
  meta_description: "Meta description",
  h1_unico: "H1 único",
  canonical: "Canonical",
  robots: "robots.txt",
  sitemap: "Sitemap",
  indexavel: "Indexável",
  viewport: "Viewport (mobile)",
};

export const businessModelLabel: Record<string, string> = {
  B2B: "B2B",
  B2C: "B2C",
  B2B2C: "B2B2C",
};

export const classificationLabel: Record<ContentClassification, string> = {
  interno: "Interno",
  confidencial: "Confidencial",
  autorizado_comercial: "Autorizado comercial",
  publico: "Público",
};

export const manualKindLabel: Record<ManualInfoKind, string> = {
  confirmada: "Confirmada",
  estimativa: "Estimativa",
  relato: "Relato",
  hipotese: "Hipótese",
};

export const manualCategoryLabel: Record<string, string> = {
  faturamento: "Faturamento",
  ticket: "Ticket",
  equipe: "Equipe",
  midia: "Mídia",
  contexto: "Contexto",
  dor: "Dor",
  expansao: "Expansão",
  crm: "CRM",
  outro: "Outro",
};

export const originLabel: Record<Origin, string> = {
  indicacao: "Indicação",
  networking: "Networking",
  evento: "Evento",
  pesquisa_manual: "Pesquisa manual",
  relacionamento: "Relacionamento",
  conhecimento_previo: "Conhecimento prévio",
  outro: "Outro",
};

export const roleLabel: Record<"admin" | "operador", string> = {
  admin: "Administrador",
  operador: "Operador",
};

export const techLabel: Record<string, string> = {
  gtm: "Google Tag Manager",
  ga4: "Google Analytics 4",
  meta_pixel: "Meta Pixel",
  hubspot: "HubSpot",
  rd_station: "RD Station",
  whatsapp: "WhatsApp Business",
  ecommerce: "E-commerce",
  chat: "Chat",
  crm: "CRM",
  ssl: "SSL",
  mobile: "Responsivo",
};

export const sourceTypeLabel: Record<string, string> = {
  brasilapi: "BrasilAPI",
  site: "Site",
  busca: "Busca",
  manual: "Manual",
  planilha: "Planilha",
  google_ads: "Google Ads",
  ia: "IA",
};

export const providerLabel: Record<string, string> = {
  groq: "Groq",
  google_ads: "Google Ads",
  google_sheets: "Google Sheets",
  pagespeed: "PageSpeed",
  brasilapi: "BrasilAPI",
};

export const priorityBadgeTitle = (p: Priority | null): string => (p ? `Prioridade ${p}` : "Sem prioridade");
