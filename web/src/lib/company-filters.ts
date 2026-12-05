/**
 * Filtros da lista de empresas. O estado vive na URL (searchParams), então a
 * visão é compartilhável e volta/avança do navegador funciona.
 */
import type { FinancialStatus, Origin, Priority, ProcessingStatus, QualificationStatus, TicketPotential } from "./types";
import { financialStatusLabel, originLabel, processingStatusLabel, qualificationLabel, ticketLabel, techLabel } from "./labels";
import type { Query } from "./api";

export const UFS = [
  "AC", "AL", "AP", "AM", "BA", "CE", "DF", "ES", "GO", "MA", "MT", "MS", "MG", "PA", "PB", "PR", "PE", "PI", "RJ", "RN", "RS", "RO", "RR", "SC", "SP", "SE", "TO",
];

export type FilterKind = "text" | "select" | "number" | "bool";

export interface FilterDef {
  key: string; // nome do parâmetro na URL e na API
  label: string;
  kind: FilterKind;
  options?: { value: string; label: string }[];
  placeholder?: string;
  min?: number;
  max?: number;
}

const opts = <T extends string>(map: Record<T, string>, skip: T[] = []) =>
  (Object.keys(map) as T[]).filter((k) => !skip.includes(k)).map((k) => ({ value: k, label: map[k] }));

export const FILTERS: FilterDef[] = [
  { key: "segment", label: "Segmento", kind: "text", placeholder: "Ex.: Varejo" },
  { key: "state", label: "UF", kind: "select", options: UFS.map((u) => ({ value: u, label: u })) },
  { key: "city", label: "Cidade", kind: "text" },
  { key: "business_model", label: "Modelo de negócio", kind: "select", options: [
    { value: "b2b", label: "B2B" }, { value: "b2c", label: "B2C" }, { value: "marketplace", label: "Marketplace" }, { value: "misto", label: "Misto" },
  ] },
  { key: "financial_status", label: "Elegibilidade", kind: "select", options: opts<FinancialStatus>(financialStatusLabel) },
  { key: "ticket_potential", label: "Ticket", kind: "select", options: opts<TicketPotential>(ticketLabel, ["indeterminado"]) },
  { key: "maturity_min", label: "Maturidade mínima", kind: "select", options: [0, 1, 2, 3, 4].map((n) => ({ value: String(n), label: `N${n}` })) },
  { key: "maturity_max", label: "Maturidade máxima", kind: "select", options: [0, 1, 2, 3, 4].map((n) => ({ value: String(n), label: `N${n}` })) },
  { key: "score_min", label: "Score mínimo", kind: "number", min: 0, max: 100 },
  { key: "score_max", label: "Score máximo", kind: "number", min: 0, max: 100 },
  { key: "priority", label: "Prioridade", kind: "select", options: (["A", "B", "C", "D"] as Priority[]).map((p) => ({ value: p, label: `Prioridade ${p}` })) },
  { key: "tech", label: "Tecnologia detectada", kind: "select", options: Object.entries(techLabel).map(([value, label]) => ({ value, label })) },
  { key: "has_cases", label: "Com cases disponíveis", kind: "bool" },
  { key: "origin", label: "Origem", kind: "select", options: opts<Origin>(originLabel) },
  { key: "processing_status", label: "Status de processamento", kind: "select", options: opts<ProcessingStatus>(processingStatusLabel) },
  { key: "qualification_status", label: "Qualificação", kind: "select", options: opts<QualificationStatus>(qualificationLabel) },
  { key: "has_manual", label: "Com informações manuais", kind: "bool" },
  { key: "completeness_min", label: "Completude mínima (%)", kind: "number", min: 0, max: 100 },
];

export const FILTER_KEYS = FILTERS.map((f) => f.key);
const FILTER_BY_KEY = Object.fromEntries(FILTERS.map((f) => [f.key, f]));

export type SortKey = "score" | "priority" | "ticket" | "updated_at" | "name";
export const SORTABLE: Record<SortKey, { label: string; defaultDesc: boolean }> = {
  score: { label: "Score", defaultDesc: true },
  priority: { label: "Prioridade", defaultDesc: false },
  ticket: { label: "Ticket", defaultDesc: true },
  updated_at: { label: "Atualizado", defaultDesc: true },
  name: { label: "Empresa", defaultDesc: false },
};

export interface CompanyListParams {
  q: string;
  page: number;
  page_size: number;
  sort: string;
  filters: Record<string, string>;
}

export const DEFAULT_SORT = "-score";
export const PAGE_SIZE = 50;

/** Lê o estado da URL. Valores desconhecidos são ignorados. */
export function parseListParams(sp: URLSearchParams): CompanyListParams {
  const filters: Record<string, string> = {};
  for (const key of FILTER_KEYS) {
    const v = sp.get(key);
    if (v) filters[key] = v;
  }
  const sort = sp.get("sort") ?? DEFAULT_SORT;
  return {
    q: sp.get("q") ?? "",
    page: Math.max(1, Number(sp.get("page")) || 1),
    page_size: PAGE_SIZE,
    sort: /^-?(score|priority|ticket|updated_at|name|processing_priority)$/.test(sort) ? sort : DEFAULT_SORT,
    filters,
  };
}

export function toApiQuery(p: CompanyListParams): Query {
  return {
    q: p.q || undefined,
    page: p.page,
    page_size: p.page_size,
    sort: p.sort,
    ...p.filters,
    has_cases: p.filters.has_cases === "1" ? true : undefined,
    has_manual: p.filters.has_manual === "1" ? true : undefined,
  };
}

/** Chips de filtros ativos: "Elegibilidade: Provável elegível". */
export function describeFilter(key: string, value: string): string {
  const def = FILTER_BY_KEY[key];
  if (!def) return `${key}: ${value}`;
  if (def.kind === "bool") return def.label;
  const opt = def.options?.find((o) => o.value === value);
  if (def.key === "maturity_min") return `Maturidade ≥ N${value}`;
  if (def.key === "maturity_max") return `Maturidade ≤ N${value}`;
  if (def.key === "score_min") return `Score ≥ ${value}`;
  if (def.key === "score_max") return `Score ≤ ${value}`;
  if (def.key === "completeness_min") return `Completude ≥ ${value}%`;
  return `${def.label}: ${opt?.label ?? value}`;
}

export function sortIndicator(sort: string, key: SortKey): "asc" | "desc" | null {
  if (sort === key) return "asc";
  if (sort === `-${key}`) return "desc";
  return null;
}

export function nextSort(current: string, key: SortKey): string {
  if (current === key) return `-${key}`;
  if (current === `-${key}`) return key;
  return SORTABLE[key].defaultDesc ? `-${key}` : key;
}

export function exportQuery(p: CompanyListParams, ids?: string[]): Query {
  const { page: _page, page_size: _size, ...rest } = toApiQuery(p);
  void _page;
  void _size;
  return { ...rest, ids: ids?.join(",") };
}
