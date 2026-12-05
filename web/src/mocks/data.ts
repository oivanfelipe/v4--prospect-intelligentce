/**
 * Dados FICTÍCIOS para o modo mock (NEXT_PUBLIC_MOCK=1), no formato real do backend.
 * Nomes, CNPJs (prefixo 99, inválidos) e domínios (*.example) não correspondem a empresas reais.
 */
import type {
  ApiCredential,
  AuditEntry,
  CaseMetricDetail,
  CaseRow,
  CaseSyncRun,
  CompanyDetail,
  CompanyHistory,
  CompanyRow,
  CompanySummary,
  DashboardData,
  DuplicateCandidate,
  Evidence,
  FinancialStatus,
  ImportBatch,
  IntelligenceReport,
  InstructionVersion,
  KnowledgeDocument,
  KnowledgeDocumentDetail,
  LabMetrics,
  LimiterState,
  ManualInformation,
  Priority,
  ProcessingOverview,
  ProcessingStatus,
  ProcessingUsage,
  QualificationStatus,
  SampleRow,
  SegmentReference,
  SettingsMap,
  Signal,
  Stage,
  StageStateInfo,
  StageState,
  StrategicRule,
  TaskRow,
  TicketPotential,
  UsageRow,
  User,
} from "@/lib/types";
import { rng } from "./rng";

const R = rng(20261205);
const NOW = new Date("2026-12-05T10:00:00-03:00");
const isoAgo = (minutes: number) => new Date(NOW.getTime() - minutes * 60_000).toISOString();
const dayAgo = (d: number) => new Date(NOW.getTime() - d * 86_400_000).toISOString().slice(0, 10);

/* ---------------- Empresas ---------------- */
const FIRST = ["Lumen", "Aurora", "Vértice", "Atlas", "Nova", "Prisma", "Solar", "Orbe", "Delta", "Boreal", "Sirius", "Aqua", "Cedro", "Ipê", "Serra", "Vitta", "Kairos", "Alameda", "Marítima", "Pálio"];
const SEGMENTS: { seg: string; sub: string; ticket: TicketPotential[]; words: string }[] = [
  { seg: "Saúde", sub: "Clínica odontológica", ticket: ["alto", "medio", "muito_alto"], words: "Odonto" },
  { seg: "Pet", sub: "Pet shop e clínica veterinária", ticket: ["medio", "alto"], words: "Pet" },
  { seg: "Logística", sub: "Transporte de cargas", ticket: ["alto", "medio"], words: "Logística" },
  { seg: "Educação", sub: "Cursos livres e idiomas", ticket: ["medio", "baixo"], words: "Educa" },
  { seg: "Construção", sub: "Engenharia e reformas", ticket: ["muito_alto", "alto"], words: "Engenharia" },
  { seg: "Alimentação", sub: "Restaurantes e delivery", ticket: ["baixo", "medio"], words: "Foods" },
  { seg: "Tecnologia", sub: "Software para pequenas empresas", ticket: ["alto", "muito_alto"], words: "Tech" },
  { seg: "Imobiliário", sub: "Administração de imóveis", ticket: ["alto", "medio"], words: "Imobiliária" },
  { seg: "Academia", sub: "Academias e personal", ticket: ["baixo", "medio"], words: "Fitness" },
  { seg: "Contabilidade", sub: "Escritório contábil", ticket: ["medio", "alto"], words: "Contábil" },
];
const UFS: [string, string][] = [["São Paulo", "SP"], ["Curitiba", "PR"], ["Belo Horizonte", "MG"], ["Porto Alegre", "RS"], ["Recife", "PE"], ["Goiânia", "GO"], ["Florianópolis", "SC"], ["Campinas", "SP"], ["Salvador", "BA"], ["Fortaleza", "CE"]];
const FIN: FinancialStatus[] = ["elegivel_confirmado", "provavelmente_elegivel", "provavelmente_elegivel", "indeterminado", "indeterminado", "provavelmente_inelegivel", "inelegivel_confirmado"];
const PROC: ProcessingStatus[] = ["pronta", "pronta", "pronta", "analise_parcial", "em_fila", "processando", "em_revisao", "reprocessamento", "falha_recuperavel", "pronta", "aguardando_cota", "pronta"];
const OPPS = [
  "Captação de leads para clínicas com agenda ociosa",
  "Automação de atendimento no WhatsApp para vendas recorrentes",
  "Rastreamento de conversões: site sem GA4 nem pixel",
  "Reativação de clientes com CRM subutilizado",
  "Tráfego pago para lançamento de nova unidade",
  "Padronização do funil: site sem captura de contato",
];

const st = (state: StageState, minutesAgo = 60 * 24): StageStateInfo => ({ at: isoAgo(minutesAgo), state, message: state === "falha" ? "Timeout ao consultar o site (30s)." : state === "indisponivel" ? "Google Ads não configurado." : null });

function stageStates(status: ProcessingStatus, hasSite: boolean): Partial<Record<Stage, StageStateInfo>> {
  const done: StageState = status === "em_fila" ? "pendente" : "concluida";
  const analyzed = status === "pronta" || status === "em_revisao";
  return {
    identify: st(status === "importada" ? "pendente" : done),
    qualify_financial: st(done),
    ticket: st(done),
    website: st(hasSite ? (status === "falha_recuperavel" ? "falha" : done) : "ignorada"),
    signals: st(R.chance(0.15) ? "falha" : done),
    demand: st(R.chance(0.25) ? "indisponivel" : done),
    match_cases: st(analyzed ? "concluida" : "pendente"),
    intelligence: st(analyzed ? "concluida" : "pendente"),
    score: st(analyzed ? "concluida" : "pendente"),
  };
}

function makeCnpj(i: number): string {
  const n = String(990000000000 + i * 137 + 1).padStart(12, "0") + "01";
  return n.slice(0, 14);
}

function makeRows(count: number): CompanyRow[] {
  const rows: CompanyRow[] = [];
  for (let i = 0; i < count; i++) {
    const seg = R.pick(SEGMENTS);
    const [city, state] = R.pick(UFS);
    const name = `${R.pick(FIRST)} ${seg.words} ${R.pick(["Ltda", "Serviços", "Group", "Center", "Brasil", "do Sul", "Prime"])}`;
    const status = PROC[i % PROC.length];
    const hasSite = !(i % 7 === 3);
    const fin = FIN[i % FIN.length];
    const score = fin === "inelegivel_confirmado" ? null : status === "pronta" || status === "em_revisao" ? R.int(31, 93) : R.chance(0.5) ? R.int(20, 60) : null;
    const ineligible = fin === "inelegivel_confirmado" || fin === "provavelmente_inelegivel";
    const priority: Priority | null = score == null || ineligible ? null : score >= 80 ? "A" : score >= 60 ? "B" : score >= 40 ? "C" : "D";
    const slug = name.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
    const qualification: QualificationStatus = fin === "provavelmente_inelegivel" ? "suspensa" : fin === "inelegivel_confirmado" ? "desqualificada" : status === "pronta" ? "qualificada" : "em_qualificacao";
    rows.push({
      id: `11111111-0000-4000-8000-${String(i + 1).padStart(12, "0")}`,
      name,
      legal_name: `${name.toUpperCase()} LTDA (fictícia)`,
      cnpj: makeCnpj(i),
      domain: hasSite ? `${slug}.example` : null,
      website: hasSite ? `https://${slug}.example` : null,
      segment: seg.seg,
      subsegment: seg.sub,
      city,
      state,
      business_model: R.pick(["B2B", "B2C", "B2B2C"]),
      financial_status: fin,
      revenue_confirmed: fin === "elegivel_confirmado",
      ticket_potential: R.pick(seg.ticket),
      marketing_maturity: status === "importada" ? null : R.int(0, 4),
      primary_opportunity: analyzedOr(status) ? R.pick(OPPS) : null,
      cases_available: R.int(0, 3),
      score,
      completeness: status === "pronta" ? R.int(80, 100) / 100 : R.int(20, 79) / 100,
      confidence: R.pick(["alta", "media", "media", "baixa"] as const),
      priority,
      priority_is_final: status === "pronta",
      processing_priority: R.int(1, 10),
      manual_priority: false,
      processing_status: status,
      qualification_status: qualification,
      stage_states: stageStates(status, hasSite),
      has_manual_info: R.chance(0.3),
      techs_detected: R.pick([["gtm", "whatsapp"], ["ga4"], ["meta_pixel", "gtm", "ssl"], [], ["hubspot", "chat"]]),
      updated_at: isoAgo(R.int(3, 60 * 24 * 9)),
    });
  }
  return rows;
}

function analyzedOr(status: ProcessingStatus) {
  return status === "pronta" || status === "em_revisao";
}

export const COMPANIES: CompanyRow[] = makeRows(28);

/* Empresa de referência com dossiê completo. */
export const FEATURED_ID = COMPANIES[0].id;
COMPANIES[0] = {
  ...COMPANIES[0],
  name: "Lumen Odonto Serviços",
  legal_name: "LUMEN ODONTO SERVICOS LTDA (fictícia)",
  domain: "lumen-odonto.example",
  website: "https://lumen-odonto.example",
  segment: "Saúde",
  subsegment: "Clínica odontológica",
  city: "Curitiba",
  state: "PR",
  business_model: "B2C",
  financial_status: "provavelmente_elegivel",
  revenue_confirmed: false,
  ticket_potential: "alto",
  marketing_maturity: 2,
  primary_opportunity: "Captação de leads para clínicas com agenda ociosa: site sem captura estruturada e sem medição de conversão.",
  cases_available: 2,
  score: 72,
  completeness: 0.88,
  confidence: "media",
  priority: "B",
  priority_is_final: true,
  processing_status: "pronta",
  qualification_status: "qualificada",
  stage_states: { ...stageStates("pronta", true) },
  has_manual_info: true,
  techs_detected: ["gtm", "whatsapp", "ssl"],
  updated_at: isoAgo(42),
};

export const USER_ADMIN: User = { id: "u-ana", email: "ana.ribeiro@v4.example", name: "Ana Ribeiro", role: "admin", can_import: true, is_active: true, last_login_at: isoAgo(30) };
export const USER_OPERATOR: User = { id: "u-bruno", email: "bruno.lima@v4.example", name: "Bruno Lima", role: "operador", can_import: true, is_active: true, last_login_at: isoAgo(90) };

/* ---------------- Detalhe ---------------- */
const TECH: Record<string, { name: string; category: string }> = {
  gtm: { name: "Google Tag Manager", category: "tag" },
  ga4: { name: "Google Analytics 4", category: "analytics" },
  meta_pixel: { name: "Meta Pixel", category: "ads" },
  hubspot: { name: "HubSpot", category: "crm" },
  whatsapp: { name: "WhatsApp Business", category: "chat" },
  chat: { name: "Chat no site", category: "chat" },
  ssl: { name: "SSL", category: "seguranca" },
};

export function buildDetail(row: CompanyRow): CompanyDetail {
  const featured = row.id === FEATURED_ID;
  const hasSite = !!row.website;
  const detectedKeys = row.techs_detected ?? [];
  const technologies = Object.keys(TECH).map((k) => {
    const detected = detectedKeys.includes(k);
    return {
      tech_key: k,
      name: TECH[k].name,
      category: TECH[k].category,
      status: (!hasSite ? "nao_analisada" : detected ? "detectada" : k === "chat" ? "inconclusiva" : "nao_detectada") as CompanyDetail["technologies"][number]["status"],
      evidence: detected ? `Trecho do HTML da página inicial contém ${TECH[k].name}` : null,
      page_url: detected && hasSite ? `${row.website}/${k === "whatsapp" ? "contato" : ""}` : null,
      method: hasSite ? (k === "ssl" ? "Certificado TLS" : "Varredura de HTML e scripts") : null,
      confidence: detected ? 0.9 : null,
    };
  });
  const evidence: Evidence[] = [
    { id: 1, stage: "identify", field: "cnpj", value: row.cnpj, source_type: "brasilapi", source_url: "https://brasilapi.com.br/api/cnpj/v1", method: "consulta por CNPJ", confidence: 0.95, collected_at: isoAgo(2000) },
    { id: 2, stage: "qualify_financial", field: "porte", value: "Microempresa", source_type: "brasilapi", source_url: null, method: "cadastro público", confidence: 0.9, collected_at: isoAgo(2000) },
    { id: 3, stage: "website", field: "tech:gtm", value: true, source_type: "site", source_url: row.website, method: "HTML da home", confidence: 0.85, collected_at: isoAgo(900) },
    { id: 4, stage: "signals", field: "noticia:abertura-unidade", value: "Nova unidade anunciada", source_type: "busca", source_url: null, method: "busca pública", confidence: 0.6, collected_at: isoAgo(600) },
    { id: 5, stage: "demand", field: "demanda:implante odontologico", value: 1900, source_type: "google_ads", source_url: null, method: "Keyword Planner", confidence: 0.7, collected_at: isoAgo(300) },
    { id: 6, stage: "intelligence", field: "hipotese:agenda", value: "Agenda com ociosidade em horários da tarde", source_type: "ia", source_url: null, method: "inferência a partir de dados públicos", confidence: 0.4, collected_at: isoAgo(120) },
  ];
  const manual: ManualInformation[] = featured
    ? [
        { id: 1, category: "faturamento", content: "Sócia informou faturamento mensal em torno de R$ 180 mil nos últimos 3 meses.", kind: "relato", source: "Indicação do diretor de relacionamento", info_date: dayAgo(12), confidence: "media", evidence_url: null, classification: "interno", external_use_allowed: false, ai_use_allowed: true, structured: { monthly_revenue: 180000 }, is_verified: false, active: true, created_at: isoAgo(60 * 24 * 12) },
        { id: 2, category: "equipe", content: "Duas recepcionistas e quatro dentistas; agenda com horários ociosos às terças e quartas à tarde.", kind: "confirmada", source: "Visita à clínica", info_date: dayAgo(4), confidence: "alta", evidence_url: "https://lumen-odonto.example/equipe", classification: "autorizado_comercial", external_use_allowed: true, ai_use_allowed: true, structured: {}, is_verified: true, active: true, created_at: isoAgo(60 * 24 * 4) },
      ]
    : [];
  const signals: Signal[] = featured
    ? [
        { kind: "noticia", category: "expansao", title: "Clínica anuncia nova unidade no bairro Batel", summary: "Nova unidade com previsão de abertura no primeiro semestre.", url: "https://noticias.example/lumen-batel", source: "Portal Regional (fictício)", location: "Curitiba/PR", published_at: dayAgo(9), relevance: 0.8 },
        { kind: "vaga", category: "equipe", title: "Auxiliar de consultório dentário", summary: null, url: "https://lumen-odonto.example/vagas", source: "Página de vagas do site", location: "Curitiba/PR", published_at: dayAgo(3), relevance: 0.5 },
        { kind: "noticia", category: "evento", title: "Clínica participa de feira de saúde", summary: null, url: null, source: "Blog do setor (fictício)", location: null, published_at: dayAgo(40), relevance: null },
      ]
    : [];
  return {
    ...row,
    origin: featured ? "indicacao" : null,
    origin_detail: featured ? "Indicação de parceiro de networking" : null,
    notes: featured ? "Dono atende pessoalmente. Preferir contato no início da semana." : null,
    phone: "(41) 3000-0000",
    profile: {
      cadastral: {
        razao_social: row.legal_name ?? "—",
        nome_fantasia: row.name,
        situacao: "ATIVA",
        data_abertura: "2016-03-14",
        porte: "ME",
        natureza_juridica: "Sociedade Empresária Limitada",
        cnae: "8630-5/04 · Atividade odontológica",
        capital_social: 80000,
        mei: false,
        simples: true,
        municipio: row.city,
        uf: row.state,
      },
      financial: {
        status: row.financial_status,
        reasons: [
          "Porte ME pelo cadastro público, sem faturamento oficial confirmado.",
          "Informação manual relatada (R$ 180 mil/mês) ainda não verificada.",
          "Sem restrição de regime ou situação cadastral.",
        ],
        min_monthly_revenue: 100000,
        revenue_confirmed: row.revenue_confirmed,
      },
      ticket: {
        potential: row.ticket_potential,
        reasons: ["Serviços recorrentes de média e alta complexidade no segmento.", "Ticket médio informado pela indicação: R$ 1.800."],
        prices: featured ? [{ texto: "Implante unitário", valor: 1800, pagina: "/servicos", trecho: "A partir de R$ 1.800" }] : [],
      },
      marketing: {
        level: row.marketing_maturity,
        points: row.marketing_maturity == null ? null : row.marketing_maturity * 10,
        reasons: ["Possui GTM, mas sem GA4 configurado nas conversões.", "Formulário de agendamento sem captura estruturada.", "WhatsApp como canal principal, sem automação."],
        seo: hasSite ? { score: 58, checks: { title_length: false, meta_description: false, h1: true, https: true }, detalhes: {} } : undefined,
        ctas: featured ? ["Agende sua avaliação", "Fale no WhatsApp"] : [],
      },
      business: {
        products: ["Implantes", "Ortodontia", "Clareamento"],
        audience: ["Adultos 25–55 anos", "Convênios e particular"],
        regions: ["Curitiba e região metropolitana"],
        business_model: row.business_model,
      },
    },
    score_breakdown: {
      criterios: {
        financeiro: { peso: 30, fracao: 0.75, motivo: "Provavelmente elegível", pontos: 22.5, avaliado: true },
        ticket: { peso: 25, fracao: 0.8, motivo: "Ticket alto", pontos: 20, avaliado: true },
        maturidade: { peso: 20, fracao: 1, motivo: "Nível 2", pontos: 20, avaliado: true },
        icp: { peso: 10, fracao: 0.5, motivo: "Segmento compatível", pontos: 5, avaliado: true },
        case: { peso: 10, fracao: 0.6, motivo: "2 cases compatíveis", pontos: 6, avaliado: true },
        momento: { peso: 5, fracao: 0, motivo: "Sem sinal recente de demanda", pontos: 0, avaliado: featured ? true : false },
      },
      peso_total: 100,
      peso_avaliado: featured ? 100 : 95,
      prioridade: { valor: row.priority, motivo: "Score na faixa B", definitiva: row.priority_is_final },
    },
    identifiers: [
      { kind: "cnpj", value: row.cnpj ?? "", is_primary: true, source: "brasilapi" },
      { kind: "dominio", value: row.domain ?? "", is_primary: true, source: "site" },
    ],
    contacts: [{ name: null, role: "Recepção", email: null, phone: "(41) 3000-0000", source: "site" }],
    addresses: [{ street: "Rua Fictícia", number: "100", district: "Batel", city: row.city, state: row.state, zip: "80420-000", source: "brasilapi" }],
    technologies,
    signals,
    search_demand: featured
      ? [
          { keyword: "implante dentário curitiba", avg_monthly_searches: 1900, range_low: null, range_high: null, competition: "alta", low_bid: 3.2, high_bid: 9.8, intent: "comercial" },
          { keyword: "dentista perto de mim", avg_monthly_searches: null, range_low: 10000, range_high: 100000, competition: "media", low_bid: 2.1, high_bid: 6.4, intent: "informacional" },
          { keyword: "clareamento dental preço", avg_monthly_searches: 480, range_low: null, range_high: null, competition: "media", low_bid: 1.8, high_bid: 4.9, intent: "comercial" },
        ]
      : [],
    pages: hasSite
      ? [
          { url: `${row.website}/`, page_type: "home", title: "Clínica Lumen Odonto" },
          { url: `${row.website}/servicos`, page_type: "servicos", title: "Serviços" },
          { url: `${row.website}/contato`, page_type: "contato", title: "Contato" },
        ]
      : [],
    evidence: featured ? evidence : evidence.slice(0, 2),
    manual_info: manual,
    case_matches: featured
      ? [
          { case_id: 11, public_name: "Clínica odontológica de Belo Horizonte", score: 86, reason: "Mesmo segmento e porte; dor de agenda ociosa resolvida por captação digital.", limitations: "Caso de 2 unidades; a Lumen está em expansão.", metrics: [{ name: "Consultas agendadas/mês", value: "+38%", change: "em 4 meses" }, { name: "Custo por lead", value: "−22%", change: null }] },
          { case_id: 14, public_name: "Rede de clínicas de estética", score: 61, reason: "Mesmo modelo de agendamento pelo WhatsApp.", limitations: "Segmento diferente (estética).", metrics: [{ name: "Taxa de comparecimento", value: "+9 pp", change: null }] },
        ]
      : [],
    cnpj_candidates: [],
    current_report_id: featured ? FEATURED_REPORT.report_id : null,
  };
}

/* ---------------- Inteligência ---------------- */
export const FEATURED_REPORT: IntelligenceReport = {
  report_id: 501,
  version: 3,
  is_current: true,
  review_status: "parcialmente_aprovada",
  model: "llama-3.3-70b-versatile",
  prompt_version: "v3",
  knowledge_version: "2026-11-28",
  tokens_in: 2140,
  tokens_out: 880,
  in_sample: true,
  sample_reason: "score_alto",
  parent_report_id: 498,
  created_at: isoAgo(180),
  created_by: "sistema",
  content: {
    company_summary: "Clínica odontológica de médio porte em Curitiba, com duas unidades e WhatsApp como principal canal de agendamento. O site capta contatos sem medir conversão, o que dificulta saber quais campanhas geram consultas.",
    business_model: "B2C, com atendimento por convênio e particular.",
    commercial_profile: "Empresa em expansão, com equipe enxuta e decisão concentrada na sócia.",
    prioritization_reason: "Score 72 com base em ticket alto e maturidade digital intermediária; faturamento ainda não confirmado.",
    key_evidence: [
      { fact: "Site com GTM e sem evento de conversão de agendamento.", source: "Diagnóstico do site" },
      { fact: "Notícia de abertura de nova unidade no bairro Batel.", source: "Portal Regional (fictício)" },
    ],
    primary_opportunity: { title: "Captação e medição de agendamentos", rationale: "Sem medição, a nova unidade depende de mídia sem retorno claro.", evidence_refs: ["Site com GTM sem conversão"] },
    secondary_opportunities: [{ title: "Lembretes automáticos pelo WhatsApp", rationale: "Canal principal sem automação.", evidence_refs: [] }],
    hypotheses: [
      { hypothesis: "A agenda da tarde deve ter ociosidade recorrente nas terças e quartas.", based_on: "Relato de equipe (informação manual, não verificada)", how_to_validate: "Perguntar à recepção o preenchimento da agenda por dia." },
      { hypothesis: "Sem GA4 nas conversões, a clínica não sabe o custo por consulta agendada.", based_on: "Tecnologias detectadas: GTM sem evento de conversão", how_to_validate: "Verificar se há evento de agendamento no GTM." },
      { hypothesis: "A nova unidade precisa de demanda local nos primeiros meses.", based_on: "Notícia de abertura de unidade", how_to_validate: "Confirmar cronograma de abertura." },
    ],
    quantitative_data: [{ label: "Buscas mensais: implante dentário curitiba", value: "1.900", source: "Google Ads (estimativa)" }],
    recommended_cases: [
      { case_code: "CASE-011", why: "Mesmo segmento e porte; dor de agenda ociosa.", how_to_use: "Mencionar a captação digital como exemplo, sem números.", limitations: "Caso de duas unidades." },
    ],
    applicable_solutions: [
      { solution: "Rastreamento de conversões (GA4 + GTM)", why: "Mede o agendamento como evento e liga às campanhas." },
      { solution: "Captura e roteamento de leads", why: "Formulário com origem e encaminhamento para a recepção." },
    ],
    commercial_arguments: ["Medir a origem de cada consulta agendada antes de ampliar mídia.", "Automatizar confirmação e reativação de pacientes pelo WhatsApp."],
    validation_questions: ["Qual é hoje a principal fonte de novos pacientes?", "Como a recepção registra quem chegou por indicação e por anúncio?", "A nova unidade já tem cronograma de abertura definido?"],
    opening_direction: "Abrir pela abertura da nova unidade e pela medição de agendamentos.",
    suggested_opening: "Vi a abertura da nova unidade no Batel. Com a expansão, quem mede melhor a origem de cada agendamento costuma crescer com menos mídia. Posso mostrar em 15 minutos como outras clínicas fizeram isso?",
    unknown_information: ["Faturamento confirmado", "Volume atual de agendamentos", "Investimento atual em mídia"],
    restrictions: ["Não citar valores de faturamento sem confirmação.", "Não mencionar o case de estética: segmento diferente."],
    confidence: "media",
    sources: ["Cadastro BrasilAPI", "Site da empresa", "Notícia regional (fictícia)"],
  },
};

/** Relatório de inteligência só existe para empresas já processadas (senão a API responde 404). */
export function intelligenceFor(row: CompanyRow): IntelligenceReport | null {
  if (row.id === FEATURED_ID) return FEATURED_REPORT;
  if (!["pronta", "em_revisao", "reprocessamento"].includes(row.processing_status)) return null;
  return buildReport(row);
}

/** Relatório gerado para qualquer empresa do mock (usado também pelo laboratório). */
export function buildReport(row: CompanyRow): IntelligenceReport {
  if (row.id === FEATURED_ID) return FEATURED_REPORT;
  const review = row.processing_status === "em_revisao" ? "nao_revisada" : "aprovada";
  return {
    report_id: 600 + COMPANIES.indexOf(row),
    version: 1,
    is_current: true,
    review_status: review,
    model: "llama-3.3-70b-versatile",
    prompt_version: "v3",
    knowledge_version: "2026-11-28",
    tokens_in: 1800,
    tokens_out: 600,
    in_sample: false,
    sample_reason: null,
    parent_report_id: null,
    created_at: isoAgo(500),
    created_by: "sistema",
    content: {
      company_summary: `${row.name} atua em ${row.segment?.toLowerCase()} em ${row.city}/${row.state}. Há sinais de prospecção possível, mas a análise depende de validação.`,
      hypotheses: [{ hypothesis: `Oportunidade em ${row.segment?.toLowerCase()} com demanda local recorrente.`, based_on: "Dados públicos e segmento", how_to_validate: "Confirmar o canal principal de vendas." }],
      commercial_arguments: ["Organizar a captação de contatos do site."],
      applicable_solutions: [{ solution: "Diagnóstico de funil", why: "Mapeia onde os contatos se perdem." }],
      validation_questions: ["Qual o canal principal de vendas hoje?"],
      suggested_opening: `Olá! Estou olhando oportunidades de crescimento em ${row.segment?.toLowerCase()} na região de ${row.city}. Posso compartilhar uma ideia rápida?`,
      unknown_information: ["Faturamento confirmado"],
      restrictions: ["Não afirmar faturamento."],
      sources: ["Dados públicos"],
    },
  };
}

export const HISTORY_FOR = (row: CompanyRow): CompanyHistory => ({
  status: [
    { field: "processing_status", old_value: null, new_value: "importada", reason: null, actor: "Bruno Lima", at: isoAgo(60 * 24 * 6) },
    { field: "processing_status", old_value: "importada", new_value: "em_fila", reason: null, actor: "sistema", at: isoAgo(60 * 24 * 6 - 30) },
    { field: "processing_status", old_value: "em_fila", new_value: row.processing_status, reason: "Pipeline concluído", actor: "sistema", at: isoAgo(60 * 24 * 5) },
  ],
  score: [
    { score: row.score ? row.score - 6 : null, completeness: 0.7, priority: row.priority, reason: "Primeiro cálculo", at: isoAgo(60 * 24 * 5) },
    { score: row.score, completeness: row.completeness, priority: row.priority, reason: "Site reanalisado: GTM detectado", at: isoAgo(60 * 24) },
  ],
});

/* ---------------- Dashboard, processamento, admin ---------------- */
export const DASHBOARD: DashboardData = {
  empresas: { importadas: 1284, elegiveis: 612, desqualificadas: 210 },
  prontas: { total: 612, hoje: 37, meta_diaria: 60, percentual_da_meta: 62 },
  em_processamento: 143,
  prioridade: { A: 48, B: 131, C: 302, D: 183, sem_prioridade: 620 },
  segmentos_top10: [
    { segmento: "Saúde", empresas: 214 },
    { segmento: "Tecnologia", empresas: 176 },
    { segmento: "Construção", empresas: 143 },
    { segmento: "Educação", empresas: 121 },
    { segmento: "Logística", empresas: 97 },
  ],
  consumo_hoje: [
    { provedor: "groq", modelo: "llama-3.3-70b-versatile", requisicoes: 96, tokens_in: 302000, tokens_out: 41000 },
    { provedor: "groq", modelo: "llama-3.1-8b-instant", requisicoes: 210, tokens_in: 88000, tokens_out: 9000 },
  ],
  limites_ia: [
    { chave: "groq:llama-3.3-70b-versatile", bloqueado_ate: null, restante_requisicoes: 904, restante_tokens: 198000, limite_diario_aprendido: 500000 },
    { chave: "groq:llama-3.1-8b-instant", bloqueado_ate: null, restante_requisicoes: 790, restante_tokens: 412000, limite_diario_aprendido: 500000 },
  ],
  falhas_24h: {
    total: 6,
    recentes: [
      { estagio: "website", erro: "Timeout ao consultar o site (30s).", em: isoAgo(35) },
      { estagio: "demand", erro: "Google Ads não configurado.", em: isoAgo(120) },
    ],
  },
  tempo_medio_processamento_s: 74.5,
  laboratorio: { taxa_aprovacao: 0.78, total_revisoes: 18, aviso: "Amostra pequena: menos de 30 revisões." },
};

export const OVERVIEW: ProcessingOverview = {
  paused: false,
  tasks_by_status: { queued: 42, running: 6, done: 1820, failed: 11, waiting_quota: 3, cancelled: 2 },
  tasks_by_stage: { website: { done: 400, failed: 4 }, demand: { done: 300, waiting_quota: 3 } },
  companies_by_processing_status: { pronta: 612, em_fila: 42, processando: 6, falha_recuperavel: 11 },
  companies_by_qualification_status: { qualificada: 612, em_qualificacao: 300, suspensa: 90, desqualificada: 210 },
  waiting_quota: 3,
  ready_today: 37,
  daily_ready_target: 60,
};

export const USAGE: ProcessingUsage = {
  periodo_dias: 7,
  consumo: [0, 1, 2, 3, 4, 5].flatMap((d): UsageRow[] => [
    { dia: dayAgo(d), provedor: "groq", modelo: "llama-3.3-70b-versatile", chamadas: 96 - d * 3, tokens_in: 302000 - d * 9000, tokens_out: 41000 - d * 800, erros_429: d === 2 ? 3 : 0, cache: 12 + d },
    { dia: dayAgo(d), provedor: "groq", modelo: "llama-3.1-8b-instant", chamadas: 210 - d * 5, tokens_in: 88000 - d * 2000, tokens_out: 9000, erros_429: 0, cache: 40 },
  ]),
  limiters: [
    { key: "groq:llama-3.3-70b-versatile", blocked_until: null, remaining_requests: 904, remaining_tokens: 198000, learned_daily_tokens: 500000, updated_at: isoAgo(5) },
    { key: "pagespeed", blocked_until: new Date(NOW.getTime() + 3600_000).toISOString(), remaining_requests: 0, remaining_tokens: null, learned_daily_tokens: null, updated_at: isoAgo(60) },
  ] as LimiterState[],
};

const TASK_STAGES: Stage[] = ["identify", "website", "signals", "demand", "match_cases", "intelligence", "score"];

export const TASKS: TaskRow[] = Array.from({ length: 64 }, (_, i) => {
  const row = COMPANIES[i % COMPANIES.length];
  const statuses = ["done", "done", "queued", "failed", "waiting_quota", "running", "done", "cancelled"] as const;
  const status = statuses[i % statuses.length];
  const stage = TASK_STAGES[i % TASK_STAGES.length];
  return {
    id: i + 1,
    company_id: row.id,
    company_name: row.name,
    stage,
    status,
    priority: 100 - i,
    attempts: status === "failed" ? 3 : R.int(0, 2),
    max_attempts: 3,
    run_after: null,
    locked_by: status === "running" ? "worker-1" : null,
    last_error: status === "failed" ? "Timeout ao consultar o site (30s)." : status === "waiting_quota" ? "Cota diária do provedor esgotada." : null,
    finished_at: status === "done" ? isoAgo(i * 7 + 3) : null,
    created_at: isoAgo(i * 7 + 20),
    updated_at: isoAgo(i * 7 + 3),
  };
});

/** Configurações no formato real: mapa plano chave → valor (mesmos defaults de settings_store.DEFAULTS). */
export const SETTINGS_MAP: SettingsMap = {
  "qualification.min_monthly_revenue": 100000,
  "qualification.mei_policy": "inelegivel_confirmado",
  "qualification.inactive_policy": "inelegivel_confirmado",
  "qualification.probably_ineligible_policy": "suspender",
  "score.weights": { financeiro: 30, ticket: 25, maturidade: 20, icp: 10, case: 10, momento: 5 },
  "score.maturity_points": { "0": 0.2, "1": 0.4, "2": 1.0, "3": 1.0, "4": 0.7 },
  "score.financial_points": { elegivel_confirmado: 1.0, provavelmente_elegivel: 0.75, indeterminado: 0.4, provavelmente_inelegivel: 0.1, inelegivel_confirmado: 0.0 },
  "score.ticket_points": { muito_alto: 1.0, alto: 0.8, medio: 0.5, baixo: 0.2 },
  "score.priority_bands": { A: 80, B: 60, C: 40 },
  "score.min_completeness_for_A": 0.6,
  "processing.aging_points_per_day": 1.0,
  "processing.manual_boost": 30,
  "processing.daily_ready_target": 150,
  "processing.paused": false,
  "processing.preferred_hours": [],
  "processing.min_priority_for_signals": 40,
  "processing.min_priority_for_demand": 50,
  "processing.min_priority_for_intelligence": 0,
  "llm.max_input_tokens": 3500,
  "llm.max_output_tokens": 2400,
  "llm.max_output_tokens_retry": 3600,
  "llm.safety_margin": 0.15,
  "v4.solutions": ["Assessoria de marketing digital", "Mídia Paga", "Criativos", "Páginas", "CRM", "Consultoria de vendas"],
  "llm.daily_token_budget_per_model": 200000,
  "llm.default_tpm": 8000,
  "llm.default_rpd": 1000,
  "llm.reasoning_effort": "low",
  "lab.min_sample_for_conclusions": 30,
  "lab.auto_sample_score": 80,
  "lab.new_prompt_sample_size": 5,
  "export.max_rows": 5000,
  "cache.keyword_days": 90,
  "cache.cnpj_days": 180,
  "cache.website_days": 30,
  "demand.uf_geo_targets": {},
  "lab.sample_rate": 0.1,
  "cases.sync_interval_hours": 6,
  "matching.weights": { desafio: 30, modelo: 25, segmento: 20, solucao: 15, resultados: 10 },
  "matching.min_score": 45,
  "identify.min_confidence": 0.75,
  "identify.min_margin": 0.25,
  "financial.signal_capital_min": 1000000,
  "financial.signal_min_age_years": 5,
  "ticket.avg_ticket_thresholds": { muito_alto: 50000, alto: 10000, medio: 1000 },
};

export const SEGMENT_REFS: SegmentReference[] = [
  { id: 1, segment: "Saúde", subsegment: "Clínica odontológica", business_model: "B2C", keywords: ["odonto", "clínica", "dentista"], cnae_prefixes: ["8630"], ticket_potential: "alto", ticket_min: 1200, ticket_max: 4000, characteristics: "Procedimentos recorrentes", arguments: "Agenda ociosa e captação", solutions: "Rastreamento de conversões", source: "Planilha interna", active: true },
  { id: 2, segment: "Tecnologia", subsegment: null, business_model: "B2B", keywords: ["software", "saas"], cnae_prefixes: ["6201"], ticket_potential: "muito_alto", ticket_min: 3000, ticket_max: 15000, characteristics: null, arguments: null, solutions: null, source: null, active: true },
  { id: 3, segment: "Academia", subsegment: null, business_model: "B2C", keywords: ["academia", "personal"], cnae_prefixes: ["9313"], ticket_potential: "baixo", ticket_min: 150, ticket_max: 400, characteristics: "Mensalidade", arguments: null, solutions: null, source: null, active: false },
  { id: 4, segment: "Construção", subsegment: "Engenharia e reformas", business_model: "B2B", keywords: ["engenharia", "reforma"], cnae_prefixes: ["4120"], ticket_potential: "alto", ticket_min: 5000, ticket_max: 30000, characteristics: "Obra sob contrato", arguments: null, solutions: null, source: null, active: true },
];

export const DOCS: KnowledgeDocument[] = [
  { id: "d-1", title: "Metodologia de diagnóstico de funil", slug: "metodologia-diagnostico-funil", category: "metodologia", classification: "interno", source_url: null, collected_at: null, file_type: "md", current_version: 4, active: true, tags: ["funil", "diagnóstico"], chunks: 38, updated_at: isoAgo(60 * 24 * 3) },
  { id: "d-2", title: "Argumentos por segmento (odonto e estética)", slug: "argumentos-segmento-odonto", category: "argumentos", classification: "autorizado_comercial", source_url: null, collected_at: null, file_type: "docx", current_version: 2, active: true, tags: ["saúde"], chunks: 22, updated_at: isoAgo(60 * 24 * 12) },
  { id: "d-3", title: "Portfólio de soluções 2026", slug: "portfolio-2026", category: "produto", classification: "publico", source_url: "https://v4company.example/solucoes", collected_at: isoAgo(60 * 24 * 40), file_type: "html", current_version: 1, active: true, tags: [], chunks: 14, updated_at: isoAgo(60 * 24 * 40) },
  { id: "d-4", title: "Contrato-modelo (rascunho)", slug: "contrato-modelo", category: "juridico", classification: "confidencial", source_url: null, collected_at: null, file_type: "pdf", current_version: 1, active: false, tags: [], chunks: 9, updated_at: isoAgo(60 * 24 * 70) },
];

export const DOC_VERSIONS: Record<string, KnowledgeDocumentDetail["versions"]> = {
  "d-1": [
    { version: 4, original_filename: "metodologia-v4.md", sha256: "a1f3", created_at: isoAgo(60 * 24 * 3) },
    { version: 3, original_filename: "metodologia-v3.md", sha256: "9c20", created_at: isoAgo(60 * 24 * 40) },
  ],
  "d-2": [{ version: 2, original_filename: "argumentos-v2.docx", sha256: "77be", created_at: isoAgo(60 * 24 * 12) }],
  "d-3": [{ version: 1, original_filename: null, sha256: null, created_at: isoAgo(60 * 24 * 40) }],
  "d-4": [{ version: 1, original_filename: "contrato-rascunho.pdf", sha256: "e0d4", created_at: isoAgo(60 * 24 * 70) }],
};

export const INSTRUCTIONS: InstructionVersion[] = [
  { id: 3, version: 3, created_at: isoAgo(60 * 24 * 2), active: true, notes: "Reforço de validação", content: "Escreva em português do Brasil, em tom consultivo e direto.\n\nNunca afirme faturamento, volume de busca ou resultado de case que não esteja nas fontes.\nDiferencie fato, hipótese e estimativa com as palavras \"confirmado\", \"hipótese\" e \"estimativa\".\nSempre inclua ao menos uma pergunta de validação." },
  { id: 2, version: 2, created_at: isoAgo(60 * 24 * 30), active: false, notes: null, content: "Escreva em português do Brasil, tom consultivo.\nNunca afirme faturamento sem fonte." },
];

export const CASES: CaseRow[] = [
  { id: 11, case_code: "CASE-011", public_name: "Clínica odontológica de Belo Horizonte", segment: "Saúde", subsegment: "Clínica odontológica", business_model: "B2C", products: [], region: "MG", v4_solutions: [], channels: [], period: "2026-T2", executive_summary: null, commercial_argument: null, evidence_url: null, metrics: [], client_name: "Cliente 023", website: null, status: "validado", is_fictitious: true, disclosure_authorized: true, owner: "Ana Ribeiro", updated_at: dayAgo(5) },
  { id: 14, case_code: "CASE-014", public_name: "Rede de clínicas de estética", segment: "Saúde", subsegment: "Estética", business_model: "B2C", products: [], region: "SP", v4_solutions: [], channels: [], period: "2026-T1", executive_summary: null, commercial_argument: null, evidence_url: null, metrics: [], client_name: "Cliente 031", website: null, status: "validado", is_fictitious: true, disclosure_authorized: false, owner: "Bruno Lima", updated_at: dayAgo(20) },
  { id: 17, case_code: "CASE-017", public_name: "Transportadora regional do Sul", segment: "Logística", subsegment: null, business_model: "B2B", products: [], region: "PR", v4_solutions: [], channels: [], period: null, executive_summary: null, commercial_argument: null, evidence_url: null, metrics: [], client_name: "Cliente 040", website: null, status: "pendente", is_fictitious: false, disclosure_authorized: false, owner: null, updated_at: dayAgo(2) },
  { id: 19, case_code: "CASE-019", public_name: "Escola de idiomas online", segment: "Educação", subsegment: null, business_model: "B2C", products: [], region: null, v4_solutions: [], channels: [], period: "2025-T4", executive_summary: null, commercial_argument: null, evidence_url: null, metrics: [], client_name: "Cliente 044", website: null, status: "validado", is_fictitious: false, disclosure_authorized: false, owner: null, updated_at: dayAgo(30) },
];

const CASE_METRICS: CaseMetricDetail[] = [
  { metric_code: "consultas_mes", category: "volume", name: "Consultas agendadas/mês", definition: null, unit: null, initial_value: 210, final_value: 290, initial_period: "2026-T1", final_period: "2026-T2", abs_change: 80, pct_change: 38.1, pp_change: null, evidence_url: null, text: null, calc_notes: "Média dos 3 meses", notes: null },
  { metric_code: "cpl", category: "custo", name: "Custo por lead", definition: null, unit: "R$", initial_value: 42, final_value: 32.8, initial_period: "2026-T1", final_period: "2026-T2", abs_change: -9.2, pct_change: -21.9, pp_change: null, evidence_url: null, text: null, calc_notes: null, notes: null },
  { metric_code: "comparecimento", category: "retencao", name: "Taxa de comparecimento", definition: null, unit: "%", initial_value: 71, final_value: 80, initial_period: "2026-T1", final_period: "2026-T2", abs_change: 9, pct_change: null, pp_change: 9, evidence_url: null, text: null, calc_notes: null, notes: "Lembretes automáticos" },
];

export const CASE_DETAILS: Record<number, CaseRow> = Object.fromEntries(
  CASES.map((c) => [
    c.id,
    {
      ...c,
      metrics: c.id === 11 ? CASE_METRICS : c.id === 14 ? CASE_METRICS.slice(2) : [],
      executive_summary: c.id === 11 ? "Captação digital estruturada para uma rede de duas unidades." : null,
      commercial_argument: c.id === 11 ? "Mostrar como a origem de cada agendamento passou a ser medida." : null,
      main_problem: c.id === 11 ? "Agenda ociosa e nenhuma medição de origem." : null,
      validation_errors: null,
    },
  ]),
);

export const CASE_RUNS: CaseSyncRun[] = [
  { id: 3, started_at: isoAgo(60 * 6), finished_at: isoAgo(60 * 6 - 1), status: "ok", stats: { linhas_lidas: 4, casos_alterados: 0 }, errors: null, triggered_by: "agendamento" },
  { id: 2, started_at: isoAgo(60 * 30), finished_at: isoAgo(60 * 30 - 2), status: "ok", stats: { linhas_lidas: 4, casos_alterados: 1 }, errors: null, triggered_by: "Ana Ribeiro" },
  { id: 1, started_at: isoAgo(60 * 80), finished_at: isoAgo(60 * 80 - 1), status: "erro", stats: null, errors: ["Aba 'Cases' não encontrada na planilha."], triggered_by: "agendamento" },
];

export const SAMPLES: SampleRow[] = COMPANIES.slice(0, 12).map((c, i) => ({
  report_id: 600 + i,
  company_id: c.id,
  company_name: c.name,
  version: 1 + (i % 3),
  segment: c.segment,
  confidence: c.confidence,
  score: c.score,
  sample_reason: (["amostragem", "score_alto", "baixa_confianca", "nova_versao"] as const)[i % 4],
  review_status: (["nao_revisada", "aprovada", "parcialmente_aprovada", "reprovada"] as const)[i % 4],
  prompt_version: "v3",
  created_at: isoAgo(60 * (i + 2)),
}));

export const LAB_METRICS: LabMetrics = {
  total_revisoes: 18,
  taxa_aprovacao: 0.78,
  por_dimensao: {
    elegibilidade: { verdicts: { aprovada: 16, parcialmente_aprovada: 1, reprovada: 1 }, taxa_aprovada: 0.89 },
    oportunidade: { verdicts: { aprovada: 13, parcialmente_aprovada: 3, reprovada: 2 }, taxa_aprovada: 0.72 },
    argumentos: { verdicts: { aprovada: 11, parcialmente_aprovada: 4, reprovada: 3 }, taxa_aprovada: 0.61 },
    cases: { verdicts: { aprovada: 6, parcialmente_aprovada: 3, reprovada: 3 }, taxa_aprovada: 0.5 },
  },
  por_segmento: { Saúde: { total: 9, taxa_aprovacao: 0.8 }, Tecnologia: { total: 5, taxa_aprovacao: 0.6 } },
  por_versao_prompt: { v2: { total: 9, taxa_aprovacao: 0.6 }, v3: { total: 9, taxa_aprovacao: 0.83 } },
  motivos_recorrentes: [
    { motivo: "Argumento genérico, sem ligação com a dor", ocorrencias: 7 },
    { motivo: "Case de segmento diferente", ocorrencias: 4 },
    { motivo: "Faturamento citado sem fonte", ocorrencias: 2 },
  ],
  aviso: "Amostra pequena: menos de 30 revisões.",
};

export const RULES: StrategicRule[] = [
  { id: 1, title: "Cases de segmento", rule: "Não citar case de segmento diferente sem justificar a compatibilidade.", context: null, segments: ["Saúde"], status: "ativa", origin: "laboratorio", origin_review_id: 12, approved_by: "Ana Ribeiro", approved_at: isoAgo(60 * 24 * 9) },
  { id: 2, title: "Agenda ociosa", rule: "Em clínicas, priorizar argumento de agenda ociosa antes de tráfego pago.", context: null, segments: ["Saúde"], status: "sugerida", origin: "laboratorio", origin_review_id: 15, approved_by: null, approved_at: null },
  { id: 3, title: "Linguagem de garantia", rule: "Evitar 'garantimos resultados' em qualquer abertura.", context: null, segments: [], status: "inativa", origin: "manual", origin_review_id: null, approved_by: "Ana Ribeiro", approved_at: isoAgo(60 * 24 * 40) },
];

export const USERS: User[] = [
  USER_ADMIN,
  USER_OPERATOR,
  { id: "u-carla", email: "carla.moura@v4.example", name: "Carla Moura", role: "operador", can_import: false, is_active: true, last_login_at: null },
  { id: "u-diego", email: "diego.s@v4.example", name: "Diego Sampaio", role: "operador", can_import: true, is_active: false, last_login_at: dayAgo(50) },
];

export const CREDENTIALS: ApiCredential[] = [
  { id: "cred-1", name: "Agente de prospecção Lisboa", key_prefix: "v4si_live_3f9a", scopes: ["companies:read", "intelligence:read"], is_active: true, rate_limit_per_minute: 60, last_used_at: isoAgo(90), revoked_at: null, created_at: dayAgo(30) },
  { id: "cred-2", name: "Integração CRM (antiga)", key_prefix: "v4si_live_8c1d", scopes: ["companies:read"], is_active: false, rate_limit_per_minute: 30, last_used_at: dayAgo(60), revoked_at: dayAgo(50), created_at: dayAgo(120) },
];

export const AUDIT: AuditEntry[] = [
  { id: 101, at: isoAgo(12), actor_type: "user", actor_id: "u-ana", action: "settings.update", entity: "setting", entity_id: "score.weights", details: { alterado: "score.weights", soma: 100 } },
  { id: 100, at: isoAgo(44), actor_type: "user", actor_id: "u-bruno", action: "company.priority", entity: "company", entity_id: COMPANIES[0].id, details: { prioridade: "B", motivo: "diretor pediu revisão" } },
  { id: 99, at: isoAgo(70), actor_type: "user", actor_id: "u-ana", action: "knowledge.update", entity: "document", entity_id: "d-2", details: { versao: 2 } },
  { id: 98, at: isoAgo(130), actor_type: "system", actor_id: null, action: "case.sync", entity: "case", entity_id: null, details: { linhas_lidas: 4 } },
  { id: 97, at: isoAgo(240), actor_type: "user", actor_id: "u-ana", action: "api_credential.create", entity: "api_credential", entity_id: "cred-1", details: { escopos: ["companies:read", "intelligence:read"] } },
  { id: 96, at: isoAgo(300), actor_type: "user", actor_id: "u-ana", action: "user.update", entity: "user", entity_id: "u-diego", details: { is_active: false } },
  { id: 95, at: isoAgo(360), actor_type: "user", actor_id: "u-bruno", action: "manual_info.create", entity: "company", entity_id: COMPANIES[0].id, details: { categoria: "equipe" } },
  { id: 94, at: isoAgo(420), actor_type: "user", actor_id: "u-bruno", action: "company.create", entity: "company", entity_id: COMPANIES[4].id, details: { origem: "networking" } },
  { id: 93, at: isoAgo(600), actor_type: "user", actor_id: "u-ana", action: "lab.review", entity: "report", entity_id: "700", details: { avaliacao_geral: "parcialmente_aprovada" } },
];

const summary = (c: CompanyRow): CompanySummary => ({ id: c.id, name: c.name, cnpj: c.cnpj, domain: c.domain, city: c.city, state: c.state, processing_status: c.processing_status });

export const DUPLICATES: DuplicateCandidate[] = [
  { id: 1, similarity: 0.93, reasons: ["CNPJ idêntico", "nomes com grafia diferente"], status: "pendente", company_a: summary(COMPANIES[0]), company_b: { ...summary(COMPANIES[5]), name: "Lumen Odonto", domain: "lumen-odonto.example", city: "Curitiba", cnpj: COMPANIES[0].cnpj }, created_at: isoAgo(300) },
  { id: 2, similarity: 0.71, reasons: ["Mesmo domínio e cidade", "CNPJ não informado em um dos registros"], status: "pendente", company_a: summary(COMPANIES[2]), company_b: { ...summary(COMPANIES[9]), name: `${COMPANIES[2].name} Filial`, cnpj: null, domain: COMPANIES[2].domain, city: COMPANIES[2].city }, created_at: isoAgo(900) },
];

export const IMPORTS: ImportBatch[] = [
  { id: "b-1", filename: "indicacoes-networking-nov.xlsx", file_type: "xlsx", sheet_name: "Planilha1", origin_label: "Networking novembro", status: "imported", total_rows: 80, imported_rows: 64, duplicate_rows: 4, invalid_rows: 3, created_at: isoAgo(60 * 24 * 6) },
  { id: "b-2", filename: "evento-saude-2026.csv", file_type: "csv", sheet_name: null, origin_label: "Evento saúde", status: "imported", total_rows: 131, imported_rows: 120, duplicate_rows: 11, invalid_rows: 0, created_at: isoAgo(60 * 24 * 20) },
];
