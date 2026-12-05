/**
 * Dados FICTÍCIOS para o modo mock (NEXT_PUBLIC_MOCK=1).
 * Nomes, CNPJs (prefixo 99, inválidos) e domínios (*.example) não correspondem a empresas reais.
 */
import type {
  AuditEntry,
  ApiCredential,
  CaseDetail,
  CaseRow,
  CaseSyncRun,
  CompanyDetail,
  CompanyRow,
  DashboardData,
  DuplicateCandidate,
  Evidence,
  FinancialStatus,
  ImportBatch,
  IntelligenceReport,
  IntelligenceOutput,
  InstructionVersion,
  InfoStage,
  KnowledgeDocument,
  LabMetrics,
  ManualInformation,
  Priority,
  ProcessingOverview,
  ProcessingStatus,
  ProcessingUsage,
  SampleRow,
  Setting,
  SegmentReference,
  Stage,
  StageState,
  StrategicRule,
  TaskRow,
  Technology,
  TicketPotential,
  User,
  Origin,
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
const PROC: ProcessingStatus[] = ["pronta", "pronta", "pronta", "analise_parcial", "em_fila", "processando", "em_revisao", "reprovada", "falha_recuperavel", "pronta", "aguardando_cota", "pronta"];
const OPPS = [
  "Captação de leads para clínicas com agenda ociosa",
  "Automação de atendimento no WhatsApp para vendas recorrentes",
  "Rastreamento de conversões: site sem GA4 nem pixel",
  "Reativação de clientes com CRM subutilizado",
  "Tráfego pago para lançamento de nova unidade",
  "Padronização do funil: site sem captura de contato",
];

function stageStates(status: ProcessingStatus, hasSite: boolean): Partial<Record<InfoStage, StageState>> {
  const done: StageState = status === "em_fila" ? "pendente" : "concluida";
  const out: Partial<Record<InfoStage, StageState>> = {
    cnpj: status === "importada" ? "pendente" : done,
    site: hasSite ? (status === "falha_recuperavel" ? "falha" : done) : "ignorada",
    tags: hasSite ? done : "ignorada",
    demanda: R.chance(0.25) ? "indisponivel" : done,
    noticias: R.chance(0.15) ? "falha" : done,
    vagas: done,
    cases: status === "pronta" ? "concluida" : "pendente",
    manual: "pendente",
  };
  if (status === "processando") out.vagas = "pendente";
  return out;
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
    // Regra do domínio: inelegível confirmado não tem score nem prioridade; provável inelegível fica suspenso sem prioridade.
    const ineligible = fin === "inelegivel_confirmado" || fin === "provavelmente_inelegivel";
    const score = fin === "inelegivel_confirmado" ? null : status === "pronta" || status === "em_revisao" ? R.int(31, 93) : R.chance(0.5) ? R.int(20, 60) : null;
    const priority: Priority | null = score == null || ineligible ? null : score >= 75 ? "A" : score >= 55 ? "B" : score >= 35 ? "C" : "D";
    const slug = name.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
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
      business_model: R.pick(["b2b", "b2c", "misto"]),
      financial_status: fin,
      revenue_confirmed: fin === "elegivel_confirmado",
      ticket_potential: R.pick(seg.ticket),
      marketing_maturity: status === "importada" ? null : R.int(0, 4),
      primary_opportunity: status === "pronta" || status === "em_revisao" ? R.pick(OPPS) : null,
      cases_available: R.int(0, 3),
      score,
      completeness: status === "pronta" ? R.int(80, 100) : R.int(20, 79),
      confidence: R.pick(["alta", "media", "media", "baixa"] as const),
      priority,
      priority_is_final: status === "pronta",
      processing_priority: R.int(1, 10),
      manual_priority: null,
      processing_status: status,
      qualification_status: fin === "provavelmente_inelegivel" ? "suspensa" : fin === "inelegivel_confirmado" ? "desqualificada" : status === "pronta" ? "qualificada" : "em_qualificacao",
      stage_states: stageStates(status, hasSite),
      has_manual_info: R.chance(0.3),
      techs_detected: R.pick([["gtm", "whatsapp"], ["ga4"], ["meta_pixel", "gtm", "ssl"], [], ["hubspot", "chat"]]),
      updated_at: isoAgo(R.int(3, 60 * 24 * 9)),
    });
  }
  return rows;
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
  business_model: "b2c",
  financial_status: "provavelmente_elegivel",
  revenue_confirmed: false,
  ticket_potential: "alto",
  marketing_maturity: 2,
  primary_opportunity: "Captação de leads para clínicas com agenda ociosa: site sem captura estruturada e sem medição de conversão.",
  cases_available: 2,
  score: 72,
  completeness: 88,
  confidence: "media",
  priority: "B",
  priority_is_final: true,
  processing_status: "pronta",
  qualification_status: "qualificada",
  stage_states: { cnpj: "concluida", site: "concluida", tags: "concluida", demanda: "indisponivel", noticias: "concluida", vagas: "concluida", cases: "concluida", manual: "concluida" },
  has_manual_info: true,
  techs_detected: ["gtm", "whatsapp", "ssl"],
  updated_at: isoAgo(42),
};

export const USER_ADMIN: User = { id: "u-ana", email: "ana.ribeiro@v4.example", name: "Ana Ribeiro", role: "admin", can_import: true, is_active: true };
export const USER_OPERATOR: User = { id: "u-bruno", email: "bruno.lima@v4.example", name: "Bruno Lima", role: "operador", can_import: true, is_active: true };

/* ---------------- Detalhe ---------------- */
const TECH_LABELS: Record<string, string> = { gtm: "Google Tag Manager", ga4: "Google Analytics 4", meta_pixel: "Meta Pixel", hubspot: "HubSpot", whatsapp: "WhatsApp Business", chat: "Chat", ssl: "SSL" };

export function buildDetail(row: CompanyRow): CompanyDetail {
  const featured = row.id === FEATURED_ID;
  const hasSite = !!row.website;
  const techs: Technology[] = ["gtm", "ga4", "meta_pixel", "hubspot", "whatsapp", "chat", "ssl"].map((k) => {
    const detected = row.techs_detected.includes(k);
    return {
      tech_key: k,
      label: TECH_LABELS[k] ?? k,
      status: !hasSite ? "nao_analisada" : detected ? "detectada" : k === "chat" ? "inconclusiva" : "nao_detectada",
      evidence: detected ? `Trecho do HTML da página inicial contém ${k === "gtm" ? "GTM-XXXX" : TECH_LABELS[k]}` : null,
      method: hasSite ? (k === "ssl" ? "Certificado TLS" : "Varredura de HTML e scripts") : null,
      page_url: detected && hasSite ? `${row.website}/${k === "whatsapp" ? "contato" : ""}` : null,
    };
  });
  const evidence: Evidence[] = [
    { id: 1, stage: "identify", field: "cnpj", value: row.cnpj ?? "", source_type: "brasilapi", source_url: "https://brasilapi.com.br/api/cnpj/v1", method: "consulta por CNPJ", excerpt: null, confidence: 0.95, is_public: true, collected_at: isoAgo(2000) },
    { id: 2, stage: "qualify_financial", field: "porte", value: "Microempresa", source_type: "brasilapi", source_url: null, method: "cadastro público", excerpt: null, confidence: 0.9, is_public: true, collected_at: isoAgo(2000) },
    { id: 3, stage: "website", field: "tech:gtm", value: true, source_type: "site", source_url: row.website, method: "HTML da home", excerpt: null, confidence: 0.85, is_public: true, collected_at: isoAgo(900) },
    { id: 4, stage: "signals", field: "noticia:abertura-unidade", value: "Nova unidade anunciada", source_type: "busca", source_url: null, method: "busca pública", excerpt: null, confidence: 0.6, is_public: true, collected_at: isoAgo(600) },
    { id: 5, stage: "demand", field: "demanda:implante odontologico", value: 1900, source_type: "google_ads", source_url: null, method: "Keyword Planner", excerpt: null, confidence: 0.7, is_public: true, collected_at: isoAgo(300) },
    { id: 6, stage: "intelligence", field: "hipotese:agenda", value: "Agenda com ociosidade em horários da tarde", source_type: "ia", source_url: null, method: "inferência a partir de dados públicos", excerpt: null, confidence: 0.4, is_public: false, collected_at: isoAgo(120) },
  ];
  const manual: ManualInformation[] = featured
    ? [
        { id: 1, category: "faturamento", content: "Sócia informou faturamento mensal em torno de R$ 180 mil nos últimos 3 meses.", kind: "relato", source: "Indicação do diretor de relacionamento", info_date: dayAgo(12), confidence: "media", evidence_url: null, classification: "interno", external_use_allowed: false, ai_use_allowed: true, structured: { monthly_revenue: 180000 }, is_verified: false, created_at: isoAgo(60 * 24 * 12) },
        { id: 2, category: "equipe", content: "Duas recepcionistas e quatro dentistas; agenda com horários ociosos às terças e quartas à tarde.", kind: "confirmada", source: "Visita à clínica", info_date: dayAgo(4), confidence: "alta", evidence_url: "https://lumen-odonto.example/equipe", classification: "autorizado_comercial", external_use_allowed: true, ai_use_allowed: true, structured: {}, is_verified: true, created_at: isoAgo(60 * 24 * 4) },
      ]
    : [];
  const candidates = row.id === COMPANIES[5].id
    ? [{ id: 901, cnpj: "99888777000166", legal_name: "CLINICA ODONTO LUMEN LTDA (fictícia)", trade_name: "Lumen Odonto", city: "Curitiba", state: "PR", match_reason: "mesmo nome e município, CNPJ diferente", status: "pendente" as const }]
    : [];
  return {
    ...row,
    origin: "indicacao" as Origin,
    origin_detail: "Indicação de parceiro de networking",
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
        monthly_revenue_min: featured ? 150000 : null,
        monthly_revenue_max: featured ? 210000 : null,
        revenue_source: featured ? "informação manual (relato)" : null,
      },
      ticket: {
        potential: row.ticket_potential,
        reasons: ["Serviços recorrentes de média e alta complexidade no segmento.", "Ticket médio informado pela indicação: R$ 1.800."],
      },
      marketing: {
        maturity: row.marketing_maturity,
        reasons: ["Possui GTM, mas sem GA4 configurado nas conversões.", "Formulário de agendamento sem captura estruturada.", "WhatsApp como canal principal, sem automação."],
        pagespeed_score: hasSite ? 58 : null,
        seo_notes: hasSite ? ["Título da home acima de 60 caracteres.", "Sem meta description na página de serviços."] : [],
      },
      business: {
        products: ["Implantes", "Ortodontia", "Clareamento"],
        audience: ["Adultos 25–55 anos", "Convênios e particular"],
        regions: ["Curitiba e região metropolitana"],
        structure: ["4 dentistas", "2 unidades (uma em implantação)"],
        business_model: row.business_model,
      },
    },
    score_breakdown: [
      { component: "Elegibilidade", points: 18, max: 25 },
      { component: "Ticket", points: 14, max: 20 },
      { component: "Maturidade digital", points: 8, max: 15, note: "N2" },
      { component: "Cases compatíveis", points: 6, max: 10 },
      { component: "Sinais públicos", points: 7, max: 10 },
      { component: "Demanda de busca", points: 0, max: 10, note: "indisponível: Google Ads não configurado (não penaliza)" },
      { component: "Informação manual", points: 9, max: 10 },
    ],
    identifiers: [{ kind: "CNPJ", value: row.cnpj ?? "" }, { kind: "Domínio", value: row.domain ?? "" }],
    contacts: [{ name: null, role: "Recepção", channel: "telefone" }],
    addresses: [{ text: `Rua Fictícia, 100 — ${row.city}/${row.state}`, kind: "comercial" }],
    technologies: techs,
    signals: featured
      ? [
          { type: "noticia", title: "Clínica anuncia nova unidade no bairro Batel", date: dayAgo(9), source: "Portal Regional (fictício)", url: "https://noticias.example/lumen-batel" },
          { type: "vaga", title: "Auxiliar de consultório dentário", date: dayAgo(3), source: "Página de vagas do site", url: "https://lumen-odonto.example/vagas" },
          { type: "noticia", title: "Clínica participa de feira de saúde", date: dayAgo(40), source: "Blog do setor (fictício)", url: null },
        ]
      : [],
    search_demand: featured
      ? [
          { keyword: "implante dentário curitiba", avg_monthly_searches: 1900, range_low: null, range_high: null, competition: "alta", low_bid: 3.2, high_bid: 9.8, intent: "comercial" },
          { keyword: "dentista perto de mim", avg_monthly_searches: null, range_low: 10000, range_high: 100000, competition: "media", low_bid: 2.1, high_bid: 6.4, intent: "informacional" },
          { keyword: "clareamento dental preço", avg_monthly_searches: 480, range_low: null, range_high: null, competition: "media", low_bid: 1.8, high_bid: 4.9, intent: "comercial" },
        ]
      : [],
    pages: hasSite ? [{ url: `${row.website}/`, page_type: "home", title: "Clínica Lumen Odonto" }, { url: `${row.website}/servicos`, page_type: "servicos", title: "Serviços" }, { url: `${row.website}/contato`, page_type: "contato", title: "Contato" }] : [],
    evidence: featured ? evidence : evidence.slice(0, 2),
    manual_info: manual,
    case_matches: featured
      ? [
          { case_id: 11, public_name: "Clínica odontológica de Belo Horizonte", score: 86, reason: "Mesmo segmento e porte; dor de agenda ociosa resolvida por captação digital.", limitations: "Caso de 2 unidades; a Lumen está em expansão.", metrics: [{ name: "Consultas agendadas/mês", value: "+38%", change: "em 4 meses" }, { name: "Custo por lead", value: "−22%", change: null }] },
          { case_id: 14, public_name: "Rede de clínicas de estética", score: 61, reason: "Mesmo modelo de agendamento pelo WhatsApp.", limitations: "Segmento diferente (estética).", metrics: [{ name: "Taxa de comparecimento", value: "+9 pp", change: null }] },
        ]
      : [],
    cnpj_candidates: candidates,
    current_report_id: featured ? "rep-0001" : null,
    priority_is_final: row.priority_is_final,
  } as CompanyDetail;
}

/* ---------------- Inteligência ---------------- */
export const FEATURED_REPORT: IntelligenceReport = {
  id: "rep-0001",
  version: 3,
  model: "llama-3.3-70b-versatile",
  generated_at: isoAgo(180),
  review_status: "parcialmente_aprovada",
  review_failed_reason: null,
  output: {
    summary: "Clínica odontológica de médio porte em Curitiba, com duas unidades e WhatsApp como principal canal de agendamento. O site capta contatos sem medir conversão, o que dificulta saber quais campanhas geram consultas.",
    hypotheses: [
      { text: "A agenda da tarde deve ter ociosidade recorrente nas terças e quartas.", basis: "Relato de equipe (informação manual, não verificada)", confidence: "media" },
      { text: "Sem GA4 nas conversões, a clínica não sabe o custo por consulta agendada.", basis: "Tecnologias detectadas: GTM sem evento de conversão", confidence: "alta" },
      { text: "A nova unidade precisa de demanda local nos primeiros meses.", basis: "Notícia de abertura de unidade", confidence: "baixa" },
    ],
    arguments: [
      { text: "Medir a origem de cada consulta agendada antes de ampliar mídia.", basis: "Lacuna de rastreamento no site" },
      { text: "Automatizar confirmação e reativação de pacientes pelo WhatsApp.", basis: "WhatsApp é o canal principal, sem automação" },
    ],
    solutions: [
      { name: "Rastreamento de conversões (GA4 + GTM)", reason: "Mede o agendamento como evento e liga às campanhas." },
      { name: "Captura e roteamento de leads", reason: "Formulário com origem e encaminhamento para a recepção." },
    ],
    validation_questions: [
      "Qual é hoje a principal fonte de novos pacientes?",
      "Como a recepção registra quem chegou por indicação e por anúncio?",
      "A nova unidade já tem cronograma de abertura definido?",
    ],
    opening: "Vi a abertura da nova unidade no Batel. Com a expansão, quem mede melhor a origem de cada agendamento costuma crescer com menos mídia. Posso mostrar em 15 minutos como outras clínicas fizeram isso?",
    suggested_message: "Olá, tudo bem? Acompanhei a abertura da nova unidade da Lumen Odonto. Trabalhamos com clínicas que querem saber de onde vêm os agendamentos antes de aumentar o investimento. Faz sentido uma conversa rápida na próxima semana?",
    unknowns: ["Faturamento confirmado", "Volume atual de agendamentos", "Investimento atual em mídia"],
    restrictions: ["Não citar valores de faturamento sem confirmação.", "Não mencionar o case de estética: segmento diferente."],
    sources: [{ label: "Cadastro BrasilAPI", url: null }, { label: "Site da empresa", url: "https://lumen-odonto.example" }, { label: "Notícia regional (fictícia)", url: "https://noticias.example/lumen-batel" }],
  },
};

export function intelligenceFor(row: CompanyRow): IntelligenceReport | null {
  if (row.id === FEATURED_ID) return FEATURED_REPORT;
  if (!["pronta", "em_revisao", "reprovada"].includes(row.processing_status)) return null;
  const o: IntelligenceOutput = {
    summary: `${row.name} atua em ${row.segment?.toLowerCase()} em ${row.city}/${row.state}. Há sinais de prospecção possível, mas a análise depende de validação.`,
    hypotheses: [{ text: `Oportunidade em ${row.segment?.toLowerCase()} com demanda local recorrente.`, basis: "Dados públicos e segmento", confidence: "baixa" }],
    arguments: [{ text: "Organizar a captação de contatos do site.", basis: "Análise do site" }],
    solutions: [{ name: "Diagnóstico de funil", reason: "Mapeia onde os contatos se perdem." }],
    validation_questions: ["Qual o canal principal de vendas hoje?"],
    opening: `Olá! Estou olhando oportunidades de crescimento em ${row.segment?.toLowerCase()} na região de ${row.city}. Posso compartilhar uma ideia rápida?`,
    suggested_message: "Mensagem de exemplo para revisão humana.",
    unknowns: ["Faturamento confirmado"],
    restrictions: ["Não afirmar faturamento."],
    sources: [{ label: "Dados públicos", url: null }],
  };
  return { id: `rep-${row.id.slice(-4)}`, version: 1, model: "llama-3.3-70b-versatile", generated_at: isoAgo(500), review_status: row.processing_status === "reprovada" ? "reprovada" : "aprovada", review_failed_reason: row.processing_status === "reprovada" ? "Opinião de prioridade sem base nos dados." : null, output: o };
}

export const HISTORY_FOR = (row: CompanyRow) => ({
  status: [
    { at: isoAgo(60 * 24 * 6), from: null, to: "importada" as ProcessingStatus, reason: null },
    { at: isoAgo(60 * 24 * 6 - 30), from: "importada" as ProcessingStatus, to: "em_fila" as ProcessingStatus, reason: null },
    { at: isoAgo(60 * 24 * 5), from: "em_fila" as ProcessingStatus, to: row.processing_status, reason: "Pipeline concluído" },
  ],
  score: [
    { at: isoAgo(60 * 24 * 5), score: row.score ? row.score - 6 : null, priority: row.priority, reason: "Primeiro cálculo" },
    { at: isoAgo(60 * 24 * 1), score: row.score, priority: row.priority, reason: "Site reanalisado: GTM detectado" },
  ],
});

/* ---------------- Dashboard, processamento, admin ---------------- */
export const DASHBOARD: DashboardData = {
  kpis: [
    { label: "Empresas na base", value: 1284, hint: "Inclui importadas e em processamento" },
    { label: "Prontas para uso", value: 612, hint: "Com score final" },
    { label: "Em processamento", value: 143, hint: "Fila + execução" },
    { label: "Duplicidades pendentes", value: 9, hint: "Revisar em Duplicidades" },
  ],
  by_priority: { A: 48, B: 131, C: 302, D: 183 },
  top_segments: [
    { segment: "Saúde", count: 214 },
    { segment: "Tecnologia", count: 176 },
    { segment: "Construção", count: 143 },
    { segment: "Educação", count: 121 },
    { segment: "Logística", count: 97 },
  ],
  tokens_today: [
    { model: "llama-3.3-70b-versatile", used: 412000, limit: 500000 },
    { model: "llama-3.1-8b-instant", used: 88000, limit: 500000 },
  ],
  ready_today: { done: 37, goal: 60 },
  failures: [
    { stage: "website", count: 4 },
    { stage: "demand", count: 2 },
  ],
  approval_rate: 0.78,
};

export const OVERVIEW: ProcessingOverview = {
  paused: false,
  tasks_by_status: { queued: 42, running: 6, done: 1820, failed: 11, waiting_quota: 3, cancelled: 2 },
  stages_by_status: {},
  ready_today: 37,
  daily_goal: 60,
};

export const USAGE: ProcessingUsage = {
  rows: [0, 1, 2, 3, 4, 5].flatMap((d) => [
    { day: dayAgo(d), provider: "groq", model: "llama-3.3-70b-versatile", calls: 96 - d * 3, tokens_in: 302000 - d * 9000, tokens_out: 41000 - d * 800, cost_brl: 0 },
    { day: dayAgo(d), provider: "groq", model: "llama-3.1-8b-instant", calls: 210 - d * 5, tokens_in: 88000 - d * 2000, tokens_out: 9000, cost_brl: 0 },
  ]),
  limits: [
    { provider: "groq", model: "llama-3.3-70b-versatile", window: "dia", used: 412000, limit: 500000 },
    { provider: "groq", model: "llama-3.3-70b-versatile", window: "minuto", used: 9, limit: 30 },
  ],
  rate_limiter: [
    { provider: "groq", state: "ok", retry_at: null },
    { provider: "brasilapi", state: "ok", retry_at: null },
    { provider: "pagespeed", state: "limitado", retry_at: new Date(NOW.getTime() + 3600_000).toISOString() },
  ],
};

export const TASKS: TaskRow[] = Array.from({ length: 64 }, (_, i) => {
  const row = COMPANIES[i % COMPANIES.length];
  const statuses = ["done", "done", "queued", "failed", "waiting_quota", "running", "done", "cancelled"] as const;
  const stages: Stage[] = ["identify", "website", "signals", "demand", "match_cases", "intelligence", "score"];
  const st = statuses[i % statuses.length];
  return {
    id: `task-${String(i + 1).padStart(4, "0")}`,
    company_id: row.id,
    company_name: row.name,
    stage: stages[i % stages.length],
    status: st,
    attempts: st === "failed" ? 3 : R.int(0, 2),
    provider: stages[i % stages.length] === "intelligence" ? "groq" : null,
    model: stages[i % stages.length] === "intelligence" ? "llama-3.3-70b-versatile" : null,
    last_error: st === "failed" ? "Timeout ao consultar o site (30s)." : st === "waiting_quota" ? "Cota diária do provedor esgotada." : null,
    updated_at: isoAgo(i * 7 + 3),
  };
});

export const SETTINGS: Setting[] = [
  { key: "qualificacao.faturamento_minimo_mensal", value: 30000, group: "qualificacao", label: "Faturamento mínimo mensal", type: "number" },
  { key: "qualificacao.politica_mei", value: true, group: "qualificacao", label: "MEI inelegível", type: "bool" },
  { key: "qualificacao.politica_inativa", value: true, group: "qualificacao", label: "Inativa inelegível", type: "bool" },
  { key: "qualificacao.suspender_provavel_inelegivel", value: true, group: "qualificacao", label: "Suspender provável inelegível", type: "bool" },
  { key: "score.peso_elegibilidade", value: 25, group: "score", label: "Peso elegibilidade", type: "number" },
  { key: "score.peso_ticket", value: 20, group: "score", label: "Peso ticket", type: "number" },
  { key: "score.peso_maturidade", value: 15, group: "score", label: "Peso maturidade", type: "number" },
  { key: "score.peso_cases", value: 10, group: "score", label: "Peso cases", type: "number" },
  { key: "score.peso_sinais", value: 10, group: "score", label: "Peso sinais", type: "number" },
  { key: "score.peso_demanda", value: 10, group: "score", label: "Peso demanda", type: "number" },
  { key: "score.peso_informacao_manual", value: 10, group: "score", label: "Peso informação manual", type: "number" },
  { key: "score.banda_a_minimo", value: 75, group: "score", label: "Banda A mínimo", type: "number" },
  { key: "score.banda_b_minimo", value: 55, group: "score", label: "Banda B mínimo", type: "number" },
  { key: "score.banda_c_minimo", value: 35, group: "score", label: "Banda C mínimo", type: "number" },
  { key: "maturidade.pontos_n1", value: 5, group: "maturidade", label: "Pontos N1", type: "number" },
  { key: "maturidade.pontos_n2", value: 10, group: "maturidade", label: "Pontos N2", type: "number" },
  { key: "maturidade.pontos_n3", value: 15, group: "maturidade", label: "Pontos N3", type: "number" },
  { key: "maturidade.pontos_n4", value: 20, group: "maturidade", label: "Pontos N4", type: "number" },
  { key: "processamento.limite_diario_groq", value: 500000, group: "processamento", label: "Limite diário Groq", type: "number" },
  { key: "processamento.meta_diaria_prontas", value: 60, group: "processamento", label: "Meta diária", type: "number" },
  { key: "processamento.concorrencia", value: 2, group: "processamento", label: "Concorrência", type: "number" },
  { key: "processamento.pausado", value: false, group: "processamento", label: "Pausado", type: "bool" },
  { key: "groq.modelo", value: "llama-3.3-70b-versatile", group: "integracoes", label: "Modelo Groq", type: "text" },
  { key: "integracoes.groq.ativo", value: true, group: "integracoes", label: "Groq ativo", type: "bool" },
  { key: "integracoes.groq.chave_configurada", value: true, group: "integracoes", label: "Chave Groq", type: "bool" },
  { key: "integracoes.google_ads.ativo", value: true, group: "integracoes", label: "Google Ads ativo", type: "bool" },
  { key: "integracoes.google_ads.chave_configurada", value: false, group: "integracoes", label: "Credencial Google Ads", type: "bool" },
  { key: "integracoes.google_sheets.ativo", value: true, group: "integracoes", label: "Google Sheets ativo", type: "bool" },
  { key: "integracoes.pagespeed.ativo", value: true, group: "integracoes", label: "PageSpeed ativo", type: "bool" },
  { key: "integracoes.brasilapi.ativo", value: true, group: "integracoes", label: "BrasilAPI ativa", type: "bool" },
];

export const SEGMENT_REFS: SegmentReference[] = [
  { id: 1, segment: "Saúde", ticket_potential: "alto", min_ticket: 1200, max_ticket: 4000, notes: "Procedimentos recorrentes" },
  { id: 2, segment: "Tecnologia", ticket_potential: "muito_alto", min_ticket: 3000, max_ticket: 15000, notes: null },
  { id: 3, segment: "Academia", ticket_potential: "baixo", min_ticket: 150, max_ticket: 400, notes: "Mensalidade" },
  { id: 4, segment: "Construção", ticket_potential: "alto", min_ticket: 5000, max_ticket: 30000, notes: "Obra sob contrato" },
];

export const DOCS: KnowledgeDocument[] = [
  { id: "d-1", title: "Metodologia de diagnóstico de funil", category: "metodologia", classification: "interno", active: true, version: 4, chunks: 38, updated_at: dayAgo(3), versions: [{ version: 4, created_at: isoAgo(60 * 24 * 3), created_by: "Ana Ribeiro", note: "Revisão da etapa de conversão" }, { version: 3, created_at: isoAgo(60 * 24 * 40), created_by: "Ana Ribeiro", note: null }] },
  { id: "d-2", title: "Argumentos por segmento (odonto e estética)", category: "argumentos", classification: "autorizado_comercial", active: true, version: 2, chunks: 22, updated_at: dayAgo(12), versions: [{ version: 2, created_at: isoAgo(60 * 24 * 12), created_by: "Bruno Lima", note: null }] },
  { id: "d-3", title: "Portfólio de soluções 2026", category: "produto", classification: "publico", active: true, version: 1, chunks: 14, updated_at: dayAgo(40), versions: [] },
  { id: "d-4", title: "Contrato-modelo (rascunho)", category: "juridico", classification: "confidencial", active: false, version: 1, chunks: 9, updated_at: dayAgo(70), versions: [] },
];

export const INSTRUCTIONS: InstructionVersion[] = [
  { version: 3, created_at: isoAgo(60 * 24 * 2), created_by: "Ana Ribeiro", active: true, content: "Escreva em português do Brasil, em tom consultivo e direto.\n\nNunca afirme faturamento, volume de busca ou resultado de case que não esteja nas fontes.\nDiferencie fato, hipótese e estimativa com as palavras \"confirmado\", \"hipótese\" e \"estimativa\".\nSempre inclua ao menos uma pergunta de validação." },
  { version: 2, created_at: isoAgo(60 * 24 * 30), created_by: "Ana Ribeiro", active: false, content: "Escreva em português do Brasil, tom consultivo.\nNunca afirme faturamento sem fonte." },
];

export const CASES: CaseRow[] = [
  { id: 11, public_name: "Clínica odontológica de Belo Horizonte", internal_name: "Cliente 023 · Odonto BH", segment: "Saúde", status: "validado", authorization: "autorizado", active: true, disclosure_authorized: true, updated_at: dayAgo(5) },
  { id: 14, public_name: "Rede de clínicas de estética", internal_name: "Cliente 031 · Estética SP", segment: "Saúde", status: "validado", authorization: "autorizado", active: true, disclosure_authorized: false, updated_at: dayAgo(20) },
  { id: 17, public_name: "Transportadora regional do Sul", internal_name: "Cliente 040 · Logística PR", segment: "Logística", status: "pendente", authorization: "pendente", active: false, disclosure_authorized: false, updated_at: dayAgo(2) },
  { id: 19, public_name: "Escola de idiomas online", internal_name: "Cliente 044 · Educação", segment: "Educação", status: "validado", authorization: "nao_autorizado", active: false, disclosure_authorized: false, updated_at: dayAgo(30) },
];

export const CASE_DETAILS: Record<number, CaseDetail> = Object.fromEntries(
  CASES.map((c) => [
    c.id,
    {
      ...c,
      metrics: [
        { name: "Consultas agendadas/mês", before: 210, after: 290, unit: "", change_abs: 80, change_pct: 38.1, change_pp: null, notes: "Média dos 3 meses" },
        { name: "Custo por lead", before: 42, after: 32.8, unit: "R$", change_abs: -9.2, change_pct: -21.9, change_pp: null, notes: null },
        { name: "Taxa de comparecimento", before: 71, after: 80, unit: "%", change_abs: 9, change_pct: null, change_pp: 9, notes: "Lembretes automáticos" },
      ],
      limitations: c.id === 11 ? "Caso de duas unidades; resultados dependem do investimento em mídia." : "Período de 60 dias.",
    },
  ]),
);

export const CASE_RUNS: CaseSyncRun[] = [
  { id: 3, started_at: isoAgo(60 * 6), finished_at: isoAgo(60 * 6 - 1), status: "ok", rows_read: 4, cases_changed: 0, message: null },
  { id: 2, started_at: isoAgo(60 * 30), finished_at: isoAgo(60 * 30 - 2), status: "ok", rows_read: 4, cases_changed: 1, message: "1 case atualizado (status de autorização)." },
  { id: 1, started_at: isoAgo(60 * 80), finished_at: isoAgo(60 * 80 - 1), status: "erro", rows_read: 0, cases_changed: 0, message: "Aba 'Cases' não encontrada na planilha." },
];

export const SAMPLES: SampleRow[] = COMPANIES.slice(0, 12).map((c, i) => ({
  report_id: `rep-s${i + 1}`,
  company_id: c.id,
  company_name: c.name,
  segment: c.segment,
  reason: ["amostragem", "score_alto", "baixa_confianca", "nova_versao"][i % 4],
  status: (["nao_avaliada", "aprovada", "parcialmente_aprovada", "reprovada"] as const)[i % 4],
  generated_at: isoAgo(60 * (i + 2)),
  version: 1 + (i % 3),
}));

export const LAB_METRICS: LabMetrics = {
  total_reviewed: 18,
  sample_warning: true,
  by_dimension: [
    { dimension: "Elegibilidade", approval_rate: 0.89, reviewed: 18 },
    { dimension: "Oportunidade", approval_rate: 0.72, reviewed: 18 },
    { dimension: "Argumentos", approval_rate: 0.61, reviewed: 18 },
    { dimension: "Cases", approval_rate: 0.5, reviewed: 12 },
    { dimension: "Restrições", approval_rate: 0.94, reviewed: 18 },
  ],
  by_version: [
    { version: 2, approval_rate: 0.6, reviewed: 9 },
    { version: 3, approval_rate: 0.83, reviewed: 9 },
  ],
  recurring_reasons: [
    { reason: "Argumento genérico, sem ligação com a dor", count: 7 },
    { reason: "Case de segmento diferente", count: 4 },
    { reason: "Faturamento citado sem fonte", count: 2 },
  ],
};

export const RULES: StrategicRule[] = [
  { id: 1, text: "Não citar case de segmento diferente sem justificar a compatibilidade.", status: "ativa", source_reports: 5, created_at: isoAgo(60 * 24 * 9) },
  { id: 2, text: "Em clínicas, priorizar argumento de agenda ociosa antes de tráfego pago.", status: "sugerida", source_reports: 3, created_at: isoAgo(60 * 20) },
  { id: 3, text: "Evitar 'garantimos resultados' em qualquer abertura.", status: "inativa", source_reports: 2, created_at: isoAgo(60 * 24 * 40) },
];

export const USERS: User[] = [USER_ADMIN, USER_OPERATOR, { id: "u-carla", email: "carla.moura@v4.example", name: "Carla Moura", role: "operador", can_import: false, is_active: true }, { id: "u-diego", email: "diego.s@v4.example", name: "Diego Sampaio", role: "operador", can_import: true, is_active: false }];

export const CREDENTIALS: ApiCredential[] = [
  { id: 1, name: "Agente de prospecção Lisboa", prefix: "v4si_live_3f9a", scopes: ["companies:read", "intelligence:read"], created_at: dayAgo(30), last_used_at: isoAgo(90), revoked_at: null },
  { id: 2, name: "Integração CRM (antiga)", prefix: "v4si_live_8c1d", scopes: ["companies:read"], created_at: dayAgo(120), last_used_at: dayAgo(60), revoked_at: dayAgo(50) },
];

export const AUDIT: AuditEntry[] = [
  { id: 101, at: isoAgo(12), actor: "Ana Ribeiro", action: "settings.update", target: "score.peso_ticket", details: "20 → 20 (sem alteração de soma)" },
  { id: 100, at: isoAgo(44), actor: "Bruno Lima", action: "company.priority", target: "Lumen Odonto Serviços", details: "B → B, motivo: diretor pediu revisão" },
  { id: 99, at: isoAgo(70), actor: "Ana Ribeiro", action: "knowledge.update", target: "Argumentos por segmento", details: "nova versão v2" },
  { id: 98, at: isoAgo(130), actor: "Sistema", action: "case.sync", target: "Planilha de cases", details: "4 linhas lidas" },
  { id: 97, at: isoAgo(240), actor: "Ana Ribeiro", action: "api_credential.create", target: "Agente de prospecção Lisboa", details: "escopos: companies:read, intelligence:read" },
  { id: 96, at: isoAgo(300), actor: "Ana Ribeiro", action: "user.update", target: "Diego Sampaio", details: "ativo: true → false" },
  { id: 95, at: isoAgo(360), actor: "Bruno Lima", action: "manual_info.create", target: "Lumen Odonto Serviços", details: "categoria: equipe" },
  { id: 94, at: isoAgo(420), actor: "Bruno Lima", action: "company.create", target: "Aqua Pet Center", details: "origem: networking" },
  { id: 93, at: isoAgo(600), actor: "Ana Ribeiro", action: "lab.review", target: "rep-s1", details: "avaliação geral: parcialmente aprovada" },
];

export const DUPLICATES: DuplicateCandidate[] = [
  { id: "dup-1", score: 0.93, reason: "CNPJ idêntico, nomes com grafia diferente", status: "pendente", a: { id: COMPANIES[0].id, name: COMPANIES[0].name, cnpj: COMPANIES[0].cnpj, domain: COMPANIES[0].domain, city: COMPANIES[0].city }, b: { id: COMPANIES[5].id, name: "Lumen Odonto", cnpj: COMPANIES[0].cnpj, domain: "lumen-odonto.example", city: "Curitiba" } },
  { id: "dup-2", score: 0.71, reason: "Mesmo domínio e cidade, CNPJ não informado em um dos registros", status: "pendente", a: { id: COMPANIES[2].id, name: COMPANIES[2].name, cnpj: COMPANIES[2].cnpj, domain: COMPANIES[2].domain, city: COMPANIES[2].city }, b: { id: COMPANIES[9].id, name: `${COMPANIES[2].name} Filial`, cnpj: null, domain: COMPANIES[2].domain, city: COMPANIES[2].city } },
];

export const IMPORTS: ImportBatch[] = [
  { id: "b-1", file_name: "indicacoes-networking-nov.xlsx", origin_label: "Networking novembro", created_at: isoAgo(60 * 24 * 6), status: "processado", imported: 64, matched_existing: 9, duplicates_flagged: 4, invalid: 3 },
  { id: "b-2", file_name: "evento-saude-2026.csv", origin_label: "Evento saúde", created_at: isoAgo(60 * 24 * 20), status: "processado", imported: 120, matched_existing: 22, duplicates_flagged: 11, invalid: 0 },
];

