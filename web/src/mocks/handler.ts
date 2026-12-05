/**
 * Roteador do modo mock. Responde às rotas de docs/API.md com os dados de ./data.ts.
 * Estado em memória: escritas (criar, editar, resolver) alteram a sessão da aba, não há persistência.
 */
import { ApiError, type Query } from "@/lib/api";
import type { CompanyCreate, CompanyDetail, CompanyRow, LocalSearchHit, Page } from "@/lib/types";
import { formatCnpj } from "@/lib/format";
import * as D from "./data";

type Handler = (m: RegExpMatchArray, q: Query, body: unknown) => unknown;
const routes: [string, RegExp, Handler][] = [];
const on = (method: string, pattern: string, fn: Handler) => routes.push([method, new RegExp(`^${pattern}$`), fn]);

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
const nf = () => new ApiError(404, "Registro não encontrado.");
const cnpjDigits = (v: unknown) => String(v ?? "").replace(/\D/g, "");

// Estado mutável da sessão mock
type ManualLike = import("@/lib/types").ManualInformation;

let companies: CompanyRow[] = [...D.COMPANIES];
const details = new Map<string, CompanyDetail>();
const manualByCompany = new Map<string, ManualLike[]>();
const docs = [...D.DOCS];
const cases = [...D.CASES];
const users = [...D.USERS];
const creds = [...D.CREDENTIALS];
const settings = [...D.SETTINGS];
const refs = [...D.SEGMENT_REFS];
const rules = [...D.RULES];
let paused = false;
let instructions = [...D.INSTRUCTIONS];
const dupes = [...D.DUPLICATES];

function detailOf(id: string): CompanyDetail {
  const row = companies.find((c) => c.id === id);
  if (!row) throw nf();
  let d = details.get(id);
  if (!d) {
    d = D.buildDetail(row);
    details.set(id, d);
  }
  const manual = manualByCompany.get(id);
  return { ...d, ...row, manual_info: manual ?? d.manual_info, has_manual_info: (manual ?? d.manual_info).length > 0 } as CompanyDetail;
}

function listFilter(q: Query): CompanyRow[] {
  const text = String(q.q ?? "").trim().toLowerCase();
  let rows = companies.filter((c) => {
    if (text && !`${c.name} ${c.domain ?? ""} ${c.cnpj ?? ""} ${c.city ?? ""}`.toLowerCase().includes(text)) return false;
    if (q.segment && c.segment !== q.segment) return false;
    if (q.state && c.state !== q.state) return false;
    if (q.city && !(c.city ?? "").toLowerCase().includes(String(q.city).toLowerCase())) return false;
    if (q.financial_status && c.financial_status !== q.financial_status) return false;
    if (q.ticket_potential && c.ticket_potential !== q.ticket_potential) return false;
    if (q.priority && c.priority !== q.priority) return false;
    if (q.processing_status && c.processing_status !== q.processing_status) return false;
    if (q.qualification_status && c.qualification_status !== q.qualification_status) return false;
    if (q.score_min !== undefined && q.score_min !== "" && (c.score ?? -1) < Number(q.score_min)) return false;
    if (q.score_max !== undefined && q.score_max !== "" && (c.score ?? 999) > Number(q.score_max)) return false;
    if (q.maturity_min !== undefined && q.maturity_min !== "" && (c.marketing_maturity ?? -1) < Number(q.maturity_min)) return false;
    if (q.maturity_max !== undefined && q.maturity_max !== "" && (c.marketing_maturity ?? 99) > Number(q.maturity_max)) return false;
    if (q.completeness_min !== undefined && q.completeness_min !== "" && c.completeness < Number(q.completeness_min)) return false;
    if (q.has_cases && c.cases_available === 0) return false;
    if (q.has_manual && !c.has_manual_info) return false;
    if (q.tech && !c.techs_detected.includes(String(q.tech))) return false;
    return true;
  });
  const sort = String(q.sort ?? "-score");
  const desc = sort.startsWith("-");
  const key = (desc ? sort.slice(1) : sort) as keyof CompanyRow;
  const val = (c: CompanyRow): number | string => {
    const v = c[key];
    if (key === "priority") return v ? (["A", "B", "C", "D"].indexOf(String(v)) + 1) : 9;
    if (key === "ticket_potential") return ["muito_alto", "alto", "medio", "baixo", "indeterminado"].indexOf(String(v));
    if (v == null) return -1;
    return typeof v === "number" || typeof v === "string" ? v : String(v);
  };
  rows = rows.sort((a, b) => {
    const va = val(a);
    const vb = val(b);
    const r = va < vb ? -1 : va > vb ? 1 : 0;
    return desc ? -r : r;
  });
  return rows;
}

function paginate<T>(items: T[], q: Query): Page<T> {
  const page = Number(q.page ?? 1);
  const size = Number(q.page_size ?? 50);
  return { items: items.slice((page - 1) * size, page * size), total: items.length, page, page_size: size };
}

/* ---------------- Auth ---------------- */
on("GET", "/auth/me", () => {
  const role = typeof window !== "undefined" ? window.localStorage.getItem("v4si.mockRole") : null;
  return role === "operador" ? D.USER_OPERATOR : D.USER_ADMIN;
});
on("POST", "/auth/login", () => D.USER_ADMIN);
on("POST", "/auth/logout", () => undefined);

/* ---------------- Empresas ---------------- */
on("GET", "/companies", (_m, q) => paginate(listFilter(q), q));
on("GET", "/companies/search-local", (_m, q) => {
  const text = String(q.q ?? "").toLowerCase().trim();
  const digits = cnpjDigits(text);
  const hits: LocalSearchHit[] = companies
    .filter((c) => (digits.length >= 8 && cnpjDigits(c.cnpj).includes(digits)) || c.name.toLowerCase().includes(text) || (c.domain ?? "").includes(text) || (c.city ?? "").toLowerCase().includes(text))
    .slice(0, 20)
    .map((c) => ({ id: c.id, name: c.name, cnpj: c.cnpj, website: c.website, city: c.city, state: c.state, priority: c.priority, processing_status: c.processing_status }));
  return hits;
});
on("POST", "/companies", (_m, _q, body) => {
  const b = body as CompanyCreate & { force?: boolean };
  const digits = cnpjDigits(b.cnpj);
  const dup = companies.find((c) => (digits && c.cnpj === digits) || (b.website && c.domain && b.website.includes(c.domain)));
  if (dup && !b.force) {
    throw new ApiError(409, { detail: "Empresa já cadastrada com este CNPJ ou domínio.", duplicate_of: { id: dup.id, name: dup.name, cnpj: dup.cnpj, domain: dup.domain } });
  }
  const id = `new-${Date.now()}`;
  const row: CompanyRow = {
    ...D.COMPANIES[1],
    id,
    name: b.name,
    legal_name: b.legal_name ?? null,
    cnpj: digits || null,
    domain: b.website ? b.website.replace(/^https?:\/\//, "").split("/")[0] : null,
    website: b.website ?? null,
    segment: b.segment ?? null,
    city: b.city ?? null,
    state: b.state ?? null,
    processing_status: b.start_enrichment ? "em_fila" : "importada",
    stage_states: {},
    score: null,
    priority: null,
    updated_at: new Date().toISOString(),
  };
  companies = [row, ...companies];
  return detailOf(id);
});
on("POST", "/companies/bulk/enrich", (_m, _q, body) => ({ queued: ((body as { ids: string[] }).ids ?? []).length }));
on("GET", "/companies/([^/]+)", (m) => detailOf(m[1]));
on("PATCH", "/companies/([^/]+)", (m, _q, body) => {
  const i = companies.findIndex((c) => c.id === m[1]);
  if (i < 0) throw nf();
  companies[i] = { ...companies[i], ...(body as Partial<CompanyRow>) };
  details.delete(m[1]);
  return detailOf(m[1]);
});
on("POST", "/companies/([^/]+)/enrich", (m) => ({ id: m[1], queued: true }));
on("POST", "/companies/([^/]+)/reprocess", (m) => ({ id: m[1], queued: true }));
on("POST", "/companies/([^/]+)/priority", (m, _q, body) => {
  const p = (body as { priority: "A" | "B" | "C" | "D" }).priority;
  companies = companies.map((c) => (c.id === m[1] ? { ...c, manual_priority: p, priority: p, priority_is_final: true } : c));
  return detailOf(m[1]);
});
on("GET", "/companies/([^/]+)/manual-info", (m) => detailOf(m[1]).manual_info);
on("POST", "/companies/([^/]+)/manual-info", (m, _q, body) => {
  const list = manualByCompany.get(m[1]) ?? [...detailOf(m[1]).manual_info];
  const b = body as Partial<ManualLike>;
  const item: ManualLike = {
    id: Date.now(),
    category: b.category ?? "outro",
    content: b.content ?? "",
    kind: (b.kind as ManualLike["kind"]) ?? "relato",
    source: b.source ?? null,
    info_date: b.info_date ?? null,
    confidence: (b.confidence as ManualLike["confidence"]) ?? "media",
    evidence_url: b.evidence_url ?? null,
    classification: (b.classification as ManualLike["classification"]) ?? "interno",
    external_use_allowed: !!b.external_use_allowed,
    ai_use_allowed: b.ai_use_allowed !== false,
    structured: {},
    is_verified: false,
    created_at: new Date().toISOString(),
  };
  manualByCompany.set(m[1], [item, ...list]);
  return item;
});
on("PATCH", "/companies/([^/]+)/manual-info/(\\d+)", (m, _q, body) => {
  const list = manualByCompany.get(m[1]) ?? [...detailOf(m[1]).manual_info];
  const next = list.map((x) => (String(x.id) === m[2] ? { ...x, ...(body as Partial<ManualLike>) } : x));
  manualByCompany.set(m[1], next);
  return next.find((x) => String(x.id) === m[2]) ?? nf();
});
on("GET", "/companies/([^/]+)/history", (m) => {
  const row = companies.find((c) => c.id === m[1]);
  if (!row) throw nf();
  return D.HISTORY_FOR(row);
});
on("GET", "/companies/([^/]+)/context", (m) => {
  const d = detailOf(m[1]);
  return { schema_version: "1.0", company: { id: d.id, name: d.name, segment: d.segment, score: d.score, priority: d.priority, primary_opportunity: d.primary_opportunity, manual_info: d.manual_info.filter((x) => x.external_use_allowed) } };
});
on("GET", "/companies/([^/]+)/intelligence", (m) => {
  const row = companies.find((c) => c.id === m[1]);
  if (!row) throw nf();
  const rep = D.intelligenceFor(row);
  if (!rep) throw new ApiError(404, "Inteligência comercial ainda não gerada para esta empresa.");
  return rep;
});
on("GET", "/companies/([^/]+)/intelligence/versions", (m) => {
  const row = companies.find((c) => c.id === m[1]);
  const rep = row && D.intelligenceFor(row);
  return rep ? [rep, { ...rep, id: `${rep.id}-v2`, version: Math.max(1, rep.version - 1), review_status: "reprovada" as const }] : [];
});
on("POST", "/companies/([^/]+)/intelligence/regenerate", () => ({ queued: true }));
on("GET", "/cnpj-candidates", () => []);
on("POST", "/cnpj-candidates/(\\d+)/resolve", () => ({ ok: true }));

/* ---------------- Duplicidades e importação ---------------- */
on("GET", "/duplicates", () => dupes.filter((d) => d.status === "pendente"));
on("POST", "/duplicates/([^/]+)/resolve", (m) => {
  const i = dupes.findIndex((d) => d.id === m[1]);
  if (i >= 0) dupes.splice(i, 1);
  return { ok: true };
});
on("GET", "/imports", () => D.IMPORTS);
on("POST", "/imports/upload", () => ({
  batch_id: "batch-mock",
  headers: ["Razão Social", "Nome Fantasia", "Telefone", "Cidade", "UF", "CNPJ", "Site", "Faturamento"],
  preview_rows: [
    { "Razão Social": "Aqua Pet Center Ltda", "Nome Fantasia": "Aqua Pet", "Telefone": "(11) 3000-1111", "Cidade": "Campinas", "UF": "SP", "CNPJ": "99.111.222/0001-33", "Site": "aquapet.example", "Faturamento": "180 mil" },
    { "Razão Social": "Boreal Contábil", "Nome Fantasia": "Boreal", "Telefone": "", "Cidade": "Recife", "UF": "PE", "CNPJ": "", "Site": "", "Faturamento": "" },
  ],
  suggested_mapping: { "Razão Social": "legal_name", "Nome Fantasia": "name", "Telefone": "phone", "Cidade": "city", "UF": "state", "CNPJ": "cnpj", "Site": "website", "Faturamento": "revenue" },
  fields: [
    { key: "name", label: "Nome" },
    { key: "legal_name", label: "Razão social" },
    { key: "cnpj", label: "CNPJ" },
    { key: "phone", label: "Telefone" },
    { key: "website", label: "Site" },
    { key: "city", label: "Cidade" },
    { key: "state", label: "UF" },
    { key: "segment", label: "Segmento" },
    { key: "revenue", label: "Faturamento" },
    { key: "employees", label: "Funcionários" },
    { key: "email", label: "E-mail" },
    { key: "address", label: "Endereço" },
    { key: "contact_name", label: "Contato" },
    { key: "notes", label: "Observações" },
  ],
}));
on("POST", "/imports/([^/]+)/confirm", () => ({ imported: 2, matched_existing: 0, duplicates_flagged: 0, invalid: 0 }));

/* ---------------- Dashboard, processamento, configurações ---------------- */
on("GET", "/dashboard", () => D.DASHBOARD);
on("GET", "/processing/overview", () => ({ ...D.OVERVIEW, paused }));
on("GET", "/processing/tasks", (_m, q) => {
  let rows = D.TASKS;
  if (q.status) rows = rows.filter((t) => t.status === q.status);
  if (q.stage) rows = rows.filter((t) => t.stage === q.stage);
  if (q.company_id) rows = rows.filter((t) => t.company_id === q.company_id);
  return paginate(rows, q);
});
on("POST", "/processing/pause", () => {
  paused = true;
  return { paused };
});
on("POST", "/processing/resume", () => {
  paused = false;
  return { paused };
});
on("POST", "/processing/tasks/([^/]+)/(retry|cancel)", () => ({ ok: true }));
on("GET", "/processing/usage", () => D.USAGE);
on("GET", "/settings", () => settings);
on("PUT", "/settings", (_m, _q, body) => {
  const b = body as { key: string; value: unknown };
  const s = settings.find((x) => x.key === b.key);
  if (s) s.value = b.value;
  else settings.push({ key: b.key, value: b.value, group: "outros", label: b.key, type: "text" });
  return { ok: true };
});
on("GET", "/segment-references", () => refs);
on("POST", "/segment-references", (_m, _q, body) => {
  const item = { id: Date.now(), notes: null, min_ticket: null, max_ticket: null, ...(body as object) } as (typeof refs)[number];
  refs.push(item);
  return item;
});
on("PATCH", "/segment-references/(\\d+)", (m, _q, body) => {
  const i = refs.findIndex((r) => String(r.id) === m[1]);
  if (i < 0) throw nf();
  refs[i] = { ...refs[i], ...(body as object) };
  return refs[i];
});
on("DELETE", "/segment-references/(\\d+)", (m) => {
  const i = refs.findIndex((r) => String(r.id) === m[1]);
  if (i >= 0) refs.splice(i, 1);
  return undefined;
});

/* ---------------- Conhecimento ---------------- */
on("GET", "/knowledge/documents", () => docs);
on("POST", "/knowledge/documents", (_m, _q, body) => {
  const b = (body ?? {}) as { title?: string; category?: string; classification?: string };
  const d = { id: `d-${Date.now()}`, title: b.title ?? "Novo documento", category: b.category ?? "outros", classification: (b.classification ?? "interno") as never, active: true, version: 1, chunks: 0, updated_at: new Date().toISOString(), versions: [] };
  docs.unshift(d as never);
  return d;
});
on("PATCH", "/knowledge/documents/([^/]+)", (m, _q, body) => {
  const i = docs.findIndex((d) => d.id === m[1]);
  if (i < 0) throw nf();
  docs[i] = { ...docs[i], ...(body as object) } as never;
  return docs[i];
});
on("DELETE", "/knowledge/documents/([^/]+)", (m) => {
  const i = docs.findIndex((d) => d.id === m[1]);
  if (i >= 0) docs.splice(i, 1);
  return undefined;
});
on("POST", "/knowledge/documents/([^/]+)/reindex", () => ({ queued: true }));
on("GET", "/knowledge/search", (_m, q) => [
  { chunk_id: 1, document_id: "d-1", title: "Metodologia de diagnóstico de funil", heading: "Etapa de conversão", text: `Trecho recuperado para "${q.q}": compare contatos recebidos com consultas agendadas antes de propor mídia.`, rank: 0.82 },
  { chunk_id: 2, document_id: "d-2", title: "Argumentos por segmento (odonto e estética)", heading: "Agenda ociosa", text: "Clínicas com horários ociosos respondem bem a lembretes automáticos e a captação com origem registrada.", rank: 0.64 },
]);
on("GET", "/knowledge/instructions", () => instructions.find((i) => i.active));
on("PUT", "/knowledge/instructions", (_m, _q, body) => {
  const content = String((body as { content: string }).content);
  const next = { version: Math.max(...instructions.map((i) => i.version)) + 1, created_at: new Date().toISOString(), created_by: "Ana Ribeiro", active: true, content };
  instructions = [next, ...instructions.map((i) => ({ ...i, active: false }))];
  return next;
});
on("GET", "/knowledge/instructions/versions", () => instructions);

/* ---------------- Cases ---------------- */
on("GET", "/cases", () => cases);
on("GET", "/cases/sync-runs", () => D.CASE_RUNS);
on("POST", "/cases/sync", () => ({ ...D.CASE_RUNS[0], id: D.CASE_RUNS[0].id + 1, started_at: new Date().toISOString(), finished_at: new Date().toISOString() }));
on("GET", "/cases/(\\d+)", (m) => {
  const d = D.CASE_DETAILS[Number(m[1])];
  if (!d) throw nf();
  return d;
});

/* ---------------- Laboratório ---------------- */
on("GET", "/lab/samples", (_m, q) => D.SAMPLES.filter((s) => (!q.reason || s.reason === q.reason) && (!q.status || s.status === q.status) && (!q.segment || (s.segment ?? "").toLowerCase().includes(String(q.segment).toLowerCase()))));
on("POST", "/lab/samples/draw", (_m, _q, body) => D.SAMPLES.slice(0, Number((body as { n: number }).n ?? 5)));
on("POST", "/lab/reports/([^/]+)/review", () => ({ ok: true }));
on("POST", "/lab/reports/([^/]+)/regenerate", () => D.FEATURED_REPORT);
on("GET", "/lab/reports/([^/]+)/compare/([^/]+)", (m) => ({
  a: { report_id: m[1], version: 3 },
  b: { report_id: m[2], version: 2 },
  changes: [
    { section: "Abertura", before: "Posso mostrar uma ideia rápida?", after: D.FEATURED_REPORT.output.opening },
    { section: "Restrições", before: null, after: "Não citar valores de faturamento sem confirmação." },
  ],
}));
on("GET", "/lab/metrics", () => D.LAB_METRICS);
on("GET", "/lab/rules", () => rules);
on("POST", "/lab/rules", (_m, _q, body) => {
  const r = { id: Date.now(), status: "sugerida" as const, source_reports: 0, created_at: new Date().toISOString(), ...(body as object) } as never;
  rules.push(r);
  return r;
});
on("PATCH", "/lab/rules/(\\d+)", (m, _q, body) => {
  const i = rules.findIndex((r) => String(r.id) === m[1]);
  if (i < 0) throw nf();
  rules[i] = { ...rules[i], ...(body as object) } as never;
  return rules[i];
});
on("POST", "/lab/rules/suggest", () => ({ suggested: 1 }));

/* ---------------- Admin ---------------- */
on("GET", "/admin/users", () => users);
on("POST", "/admin/users", (_m, _q, body) => {
  const u = { id: `u-${Date.now()}`, is_active: true, ...(body as object) } as never;
  users.push(u);
  return u;
});
on("PATCH", "/admin/users/([^/]+)", (m, _q, body) => {
  const i = users.findIndex((u) => u.id === m[1]);
  if (i < 0) throw nf();
  users[i] = { ...users[i], ...(body as object) };
  return users[i];
});
on("GET", "/admin/api-credentials", () => creds);
on("POST", "/admin/api-credentials", (_m, _q, body) => {
  const b = body as { name: string; scopes: string[] };
  const cred = { id: creds.length + 1, name: b.name, prefix: "v4si_live_" + Math.random().toString(16).slice(2, 6), scopes: b.scopes, created_at: new Date().toISOString(), last_used_at: null, revoked_at: null };
  creds.push(cred);
  return { credential: cred, key: `v4si_live_${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}` };
});
on("POST", "/admin/api-credentials/(\\d+)/revoke", (m) => {
  const c = creds.find((x) => x.id === Number(m[1]));
  if (c) c.revoked_at = new Date().toISOString();
  return undefined;
});
on("GET", "/admin/audit", (_m, q) => {
  const rows = q.action ? D.AUDIT.filter((a) => a.action === q.action) : D.AUDIT;
  return rows.slice(0, Number(q.limit ?? 100));
});

/* ---------------- Exportação (download) ---------------- */
function exportRows(q: Query): CompanyRow[] {
  const ids = String(q.ids ?? "").split(",").filter(Boolean);
  return ids.length ? companies.filter((c) => ids.includes(c.id)) : listFilter(q);
}

/* ---------------- Dispatcher ---------------- */
function matchRoute(method: string, path: string) {
  for (const [m, re, fn] of routes) {
    if (m !== method) continue;
    const match = path.match(re);
    if (match) return { fn, match };
  }
  return null;
}

export async function mockRequest<T>(method: string, path: string, query: Query, body: unknown): Promise<T> {
  await sleep(120);
  const route = matchRoute(method, path.split("?")[0]);
  if (!route) {
    throw new ApiError(404, `Rota mock não implementada: ${method} ${path}`);
  }
  return route.fn(route.match, query, body) as T;
}

export async function mockDownload(path: string, query: Query, fallbackName: string): Promise<void> {
  if (!path.startsWith("/exports/companies")) {
    return; // template de cases: sem arquivo real no mock
  }
  const rows = exportRows(query);
  const header = ["id", "nome", "cnpj", "site", "segmento", "cidade", "uf", "elegibilidade", "score", "prioridade"];
  const body = rows.map((c) => [c.id, c.name, formatCnpj(c.cnpj), c.website ?? "", c.segment ?? "", c.city ?? "", c.state ?? "", c.financial_status, c.score ?? "", c.priority ?? ""].join(";"));
  const blob = new Blob([[header.join(";"), ...body].join("\n")], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = fallbackName.replace(/\.(xlsx|json)$/, ".csv");
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
