"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
  type RowSelectionState,
  type VisibilityState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, Building2, Columns3, Download, Eye, Pencil, RefreshCw, Search, Sparkles, Upload, X } from "lucide-react";
import { toast } from "sonner";
import { api, download } from "@/lib/api";
import type { CompanyRow, Page } from "@/lib/types";
import { formatInt, formatRelative, formatDateTime } from "@/lib/format";
import { confidenceLabel } from "@/lib/labels";
import { infoStageStates } from "@/lib/stages";
import {
  exportQuery,
  nextSort,
  sortIndicator,
  SORTABLE,
  toApiQuery,
  type CompanyListParams,
  type SortKey,
} from "@/lib/company-filters";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Menu, Popover } from "@/components/ui/popover";
import { EmptyState } from "@/components/ui/empty-state";
import { Pagination } from "@/components/ui/pagination";
import { TableSkeleton } from "@/components/ui/skeleton";
import { DataTable, TD, TH, THead, TR, TableWrap } from "@/components/ui/table";
import { PriorityBadge } from "@/components/ui/priority-badge";
import { ScoreBar, Maturity } from "@/components/ui/score-bar";
import { StageChips } from "@/components/ui/stage-chips";
import { cn } from "@/lib/utils";
import { EligibilityBadge, NameCell, ProcessingStatusDot, TicketText, CnpjText } from "./cells";
import { FiltersBar } from "./filters-bar";
import { ExportMenu } from "./export-menu";
import { PriorityDialog } from "./priority-dialog";

type ColKey =
  | "select"
  | "name"
  | "score"
  | "segment"
  | "city"
  | "cnpj"
  | "eligibility"
  | "ticket"
  | "maturity"
  | "info"
  | "opportunity"
  | "cases"
  | "priority"
  | "completeness"
  | "confidence"
  | "status"
  | "updated"
  | "actions";

interface ColDef {
  id: ColKey;
  label: string;
  width: number;
  sort?: SortKey;
  /** Colunas pinadas: Empresa e Score ficam visíveis ao rolar horizontalmente. */
  pin?: { side: "left"; offset: number } | { side: "right"; offset: number };
  configurable: boolean;
  align?: "left" | "right" | "center";
}

export const COLUMNS: ColDef[] = [
  { id: "select", label: "Seleção", width: 40, configurable: false, pin: { side: "left", offset: 0 } },
  { id: "name", label: "Empresa", width: 260, configurable: false, pin: { side: "left", offset: 40 } },
  { id: "score", label: "Score", width: 200, sort: "score", configurable: false, pin: { side: "left", offset: 300 } },
  { id: "segment", label: "Segmento", width: 170, configurable: true },
  { id: "city", label: "Cidade / UF", width: 160, configurable: true },
  { id: "cnpj", label: "CNPJ", width: 170, configurable: true },
  { id: "eligibility", label: "Elegibilidade", width: 180, configurable: true },
  { id: "ticket", label: "Ticket", width: 110, sort: "ticket", configurable: true },
  { id: "maturity", label: "Maturidade", width: 160, configurable: true },
  { id: "info", label: "Informações coletadas", width: 470, configurable: true },
  { id: "opportunity", label: "Oportunidade principal", width: 260, configurable: true },
  { id: "cases", label: "Cases", width: 80, align: "right", configurable: true },
  { id: "priority", label: "Prioridade", width: 130, sort: "priority", configurable: true },
  { id: "completeness", label: "Completude", width: 110, align: "right", configurable: true },
  { id: "confidence", label: "Confiança", width: 110, configurable: true },
  { id: "status", label: "Status", width: 200, configurable: true },
  { id: "updated", label: "Atualizado", width: 130, sort: "updated_at", configurable: true },
  { id: "actions", label: "Ações", width: 56, configurable: false, pin: { side: "right", offset: 0 } },
];

const DEFAULT_HIDDEN: ColKey[] = ["confidence", "completeness", "cases", "cnpj"];
const STORAGE_KEY = "v4si.companies.columns.v1";

/** Visibilidade de colunas persistida em localStorage. */
function useColumnVisibility(): [VisibilityState, (next: VisibilityState) => void, () => void] {
  const [state, setState] = useState<VisibilityState>(() => {
    const base: VisibilityState = Object.fromEntries(COLUMNS.map((c) => [c.id, !DEFAULT_HIDDEN.includes(c.id)]));
    return base;
  });
  useEffect(() => {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (raw) setState((prev) => ({ ...prev, ...(JSON.parse(raw) as VisibilityState) }));
    } catch {
      /* localStorage indisponível: usa padrão */
    }
  }, []);
  const set = (next: VisibilityState) => {
    setState(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    } catch {
      /* ignora */
    }
  };
  const reset = () => {
    try {
      window.localStorage.removeItem(STORAGE_KEY);
    } catch {
      /* ignora */
    }
    setState(Object.fromEntries(COLUMNS.map((c) => [c.id, !DEFAULT_HIDDEN.includes(c.id)])));
  };
  return [state, set, reset];
}

function useDebounced(value: string, ms: number): string {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

interface Props {
  params: CompanyListParams;
  onParams: (patch: Partial<CompanyListParams> & { filterKey?: string; filterValue?: string; clearFilters?: boolean }) => void;
  onOpen: (id: string) => void;
}

export function CompaniesTable({ params, onParams, onOpen }: Props) {
  const qc = useQueryClient();
  const [visibility, setVisibility, resetVisibility] = useColumnVisibility();
  const [rowSelection, setRowSelection] = useState<RowSelectionState>({});
  const [search, setSearch] = useState(params.q);
  const debouncedSearch = useDebounced(search, 250);
  const [priorityFor, setPriorityFor] = useState<CompanyRow | null>(null);

  // Busca instantânea: sincroniza o termo debounced com a URL.
  useEffect(() => {
    if (debouncedSearch !== params.q) onParams({ q: debouncedSearch, page: 1 });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [debouncedSearch]);
  useEffect(() => setSearch(params.q), [params.q]);

  // Seleção não sobrevive a troca de página/filtro.
  const scopeKey = JSON.stringify([params.page, params.q, params.filters, params.sort]);
  useEffect(() => setRowSelection({}), [scopeKey]);

  const apiQuery = toApiQuery(params);
  const list = useQuery({
    queryKey: ["companies", apiQuery],
    queryFn: () => api<Page<CompanyRow>>("/companies", { query: apiQuery }),
    placeholderData: keepPreviousData,
  });

  const enrich = useMutation({
    mutationFn: (id: string) => api(`/companies/${id}/enrich`, { method: "POST" }),
    onSuccess: () => {
      toast.success("Enriquecimento iniciado. A empresa aparece atualizada na lista em instantes.");
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
  });

  const bulkEnrich = useMutation({
    mutationFn: (ids: string[]) => api<{ queued: number }>("/companies/bulk/enrich", { method: "POST", body: { ids } }),
    onSuccess: (res, ids) => {
      toast.success(`${formatInt(res?.queued ?? ids.length)} empresa(s) enviadas para enriquecimento.`);
      setRowSelection({});
      qc.invalidateQueries({ queryKey: ["companies"] });
    },
  });

  const rows = list.data?.items ?? [];
  const total = list.data?.total ?? 0;
  const selectedIds = Object.keys(rowSelection).filter((id) => rowSelection[id]);

  const columns = useMemo(() => {
    const h = createColumnHelper<CompanyRow>();
    return [
      h.display({
        id: "select",
        header: ({ table }) => (
          <IndeterminateCheckbox
            aria-label="Selecionar todas as empresas da página"
            checked={table.getIsAllPageRowsSelected()}
            indeterminate={table.getIsSomePageRowsSelected()}
            onChange={table.getToggleAllPageRowsSelectedHandler()}
          />
        ),
        cell: ({ row }) => (
          <Checkbox
            aria-label={`Selecionar ${row.original.name}`}
            checked={row.getIsSelected()}
            onChange={row.getToggleSelectedHandler()}
            onClick={(e) => e.stopPropagation()}
          />
        ),
      }),
      h.accessor("name", {
        id: "name",
        header: "Empresa",
        cell: ({ row }) => (
          <button type="button" onClick={(e) => { e.stopPropagation(); onOpen(row.original.id); }} className="block w-full min-w-0 rounded-sm text-left hover:underline">
            <NameCell company={row.original} />
          </button>
        ),
      }),
      h.accessor("score", {
        id: "score",
        header: "Score",
        cell: ({ row }) => (
          <div className="flex items-center gap-2">
            <ScoreBar value={row.original.score} />
            {!row.original.priority_is_final && row.original.score != null && (
              <span className="text-[11.5px] text-muted">provisório</span>
            )}
          </div>
        ),
      }),
      h.accessor("segment", { id: "segment", header: "Segmento", cell: ({ getValue }) => <span className="block truncate" title={getValue() ?? undefined}>{getValue() ?? "—"}</span> }),
      h.display({
        id: "city",
        header: "Cidade / UF",
        cell: ({ row }) => {
          const { city, state } = row.original;
          return <span className="whitespace-nowrap">{city ? `${city}${state ? ` / ${state}` : ""}` : state ?? "—"}</span>;
        },
      }),
      h.accessor("cnpj", { id: "cnpj", header: "CNPJ", cell: ({ getValue }) => <CnpjText value={getValue()} /> }),
      h.accessor("financial_status", { id: "eligibility", header: "Elegibilidade", cell: ({ getValue }) => <EligibilityBadge status={getValue()} /> }),
      h.accessor("ticket_potential", { id: "ticket", header: "Ticket", cell: ({ getValue }) => <TicketText value={getValue()} /> }),
      h.accessor("marketing_maturity", { id: "maturity", header: "Maturidade", cell: ({ getValue }) => <Maturity level={getValue()} /> }),
      h.display({
        id: "info",
        header: "Informações coletadas",
        cell: ({ row }) => <StageChips states={infoStageStates(row.original)} hasManual={row.original.has_manual_info} />,
      }),
      h.accessor("primary_opportunity", {
        id: "opportunity",
        header: "Oportunidade principal",
        cell: ({ getValue }) => {
          const v = getValue();
          return v ? <span className="block max-w-[240px] truncate text-gray-800" title={v}>{v}</span> : <span className="text-gray-500">—</span>;
        },
      }),
      h.accessor("cases_available", { id: "cases", header: "Cases", cell: ({ getValue }) => <span className="tabular-nums">{getValue()}</span> }),
      h.accessor("priority", { id: "priority", header: "Prioridade", cell: ({ row }) => <PriorityBadge priority={row.original.priority} /> }),
      h.accessor("completeness", { id: "completeness", header: "Completude", cell: ({ getValue }) => <span className="tabular-nums">{Math.round(getValue() * 100)}%</span> }),
      h.accessor("confidence", { id: "confidence", header: "Confiança", cell: ({ getValue }) => (getValue() ? confidenceLabel[getValue()!] : "—") }),
      h.accessor("processing_status", { id: "status", header: "Status", cell: ({ getValue }) => <ProcessingStatusDot status={getValue()} /> }),
      h.accessor("updated_at", {
        id: "updated",
        header: "Atualizado",
        cell: ({ getValue }) => (
          <time dateTime={getValue() ?? undefined} title={formatDateTime(getValue())} className="whitespace-nowrap text-gray-700">
            {formatRelative(getValue())}
          </time>
        ),
      }),
      h.display({
        id: "actions",
        header: () => <span className="sr-only">Ações</span>,
        cell: ({ row }) => {
          const c = row.original;
          return (
            <div onClick={(e) => e.stopPropagation()}>
              <Menu
                label={`Ações para ${c.name}`}
                items={[
                  { label: "Abrir dossiê", icon: <Eye className="size-4" />, onSelect: () => onOpen(c.id) },
                  { label: "Enriquecer", icon: <RefreshCw className="size-4" />, onSelect: () => enrich.mutate(c.id) },
                  { label: "Prioridade", icon: <Pencil className="size-4" />, onSelect: () => setPriorityFor(c) },
                  { label: "Exportar JSON", icon: <Download className="size-4" />, onSelect: () => void download("/exports/companies", { format: "json", ids: c.id }, `${c.name}.json`), separatorBefore: true },
                ]}
                trigger={
                  <span className="inline-flex size-8 items-center justify-center rounded-md text-gray-700 hover:bg-gray-100 hover:text-gray-900">
                    <span className="sr-only">Ações</span>
                    <MoreIcon />
                  </span>
                }
              />
            </div>
          );
        },
      }),
    ];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [onOpen]);

  const table = useReactTable({
    data: rows,
    columns,
    state: { rowSelection, columnVisibility: visibility },
    getRowId: (r) => r.id,
    onRowSelectionChange: setRowSelection,
    getCoreRowModel: getCoreRowModel(),
    enableRowSelection: true,
    manualPagination: true,
    manualSorting: true,
  });

  const hasFilters = params.q !== "" || Object.keys(params.filters).length > 0;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      {/* Barra de ferramentas */}
      <div className="space-y-2.5 border-b border-gray-200 px-6 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full max-w-sm min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-gray-600" aria-hidden="true" />
            <Input
              type="search"
              aria-label="Buscar empresas por nome, site, CNPJ ou cidade"
              placeholder="Buscar por nome, site, CNPJ ou cidade"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-8"
            />
          </div>
          <FiltersBar
            filters={params.filters}
            onSetFilter={(key, value) => onParams({ filterKey: key, filterValue: value, page: 1 })}
            onClearAll={() => onParams({ clearFilters: true, q: "", page: 1 })}
          />
          <div className="ml-auto flex items-center gap-2">
            <ColumnsConfig visibility={visibility} onChange={setVisibility} onReset={resetVisibility} />
            <ExportMenu query={exportQuery(params)} label="Exportar resultado" />
          </div>
        </div>
        <div className="flex items-center justify-between text-[12.5px] text-gray-700">
          <span className="tabular-nums">
            {list.isFetching && !list.isPending ? "Atualizando…" : `${formatInt(total)} empresa(s)`}
            {hasFilters && " com os filtros atuais"}
          </span>
          <span className="hidden items-center gap-1 xl:flex">
            <Sparkles className="size-3.5 text-gray-500" aria-hidden="true" />
            Desconhecido aparece como “—”; nunca como zero.
          </span>
        </div>
      </div>

      {/* Ações em massa */}
      {selectedIds.length > 0 && (
        <div role="region" aria-label="Ações em massa" className="flex flex-wrap items-center gap-2 bg-graphite px-6 py-2 text-white">
          <span className="text-[13px] font-medium tabular-nums">{selectedIds.length} selecionada(s)</span>
          <span className="mx-1 h-4 w-px bg-white/20" aria-hidden="true" />
          <Button variant="secondary" size="sm" className="border-white/20 bg-white/5 text-white hover:bg-white/10" loading={bulkEnrich.isPending} onClick={() => bulkEnrich.mutate(selectedIds)}>
            <Sparkles className="size-3.5" aria-hidden="true" />
            Enriquecer selecionadas
          </Button>
          <ExportMenu query={{ ids: selectedIds.join(",") }} label="Exportar selecionadas" size="sm" />
          <Button variant="ghost" size="sm" className="text-white hover:bg-white/10 hover:text-white" onClick={() => setRowSelection({})}>
            <X className="size-3.5" aria-hidden="true" />
            Limpar seleção
          </Button>
        </div>
      )}

      {/* Tabela */}
      {list.isPending ? (
        <TableSkeleton rows={10} cols={8} />
      ) : list.isError ? (
        <EmptyState
          title="Não foi possível carregar as empresas"
          description="Verifique a conexão com o servidor e tente de novo."
          action={
            <Button variant="secondary" onClick={() => list.refetch()}>
              Tentar novamente
            </Button>
          }
        />
      ) : rows.length === 0 ? (
        <EmptyState
          icon={<Building2 />}
          title={hasFilters ? "Nenhuma empresa com esses filtros" : "Nenhuma empresa cadastrada ainda"}
          description={
            hasFilters
              ? "Remova alguns filtros ou ajuste a busca para ver mais resultados."
              : "Cadastre uma empresa pela pesquisa individual ou importe uma planilha de indicações."
          }
          action={
            hasFilters ? (
              <Button variant="secondary" onClick={() => onParams({ clearFilters: true, q: "", page: 1 })}>
                Limpar filtros
              </Button>
            ) : (
              <div className="flex gap-2">
                <Link href="/empresas/nova" className="inline-flex h-8 items-center rounded-md bg-v4-red-dark px-3 text-[13px] font-medium text-white hover:bg-v4-red-deeper">
                  Cadastrar empresa
                </Link>
                <Link href="/importar" className="inline-flex h-8 items-center gap-2 rounded-md border border-gray-300 bg-white px-3 text-[13px] font-medium text-gray-900 hover:bg-gray-50">
                  <Upload className="size-3.5" aria-hidden="true" /> Importar planilha
                </Link>
              </div>
            )
          }
        />
      ) : (
        <TableWrap className="min-h-0 flex-1">
          <DataTable className="min-w-max" aria-label="Lista de empresas" aria-rowcount={total}>
            <THead>
              {table.getHeaderGroups().map((hg) => (
                <tr key={hg.id}>
                  {hg.headers.map((header) => {
                    const def = COLUMNS.find((c) => c.id === header.column.id);
                    if (!def || visibility[def.id] === false) return null;
                    const ind = def.sort ? sortIndicator(params.sort, def.sort) : null;
                    return (
                      <TH
                        key={header.id}
                        style={{ width: def.width, minWidth: def.width, ...pinStyle(def) }}
                        className={cn(pinClass(def), def.align === "right" && "text-right")}
                        aria-sort={ind === "asc" ? "ascending" : ind === "desc" ? "descending" : def.sort ? "none" : undefined}
                      >
                        {def.sort ? (
                          <button
                            type="button"
                            onClick={() => onParams({ sort: nextSort(params.sort, def.sort!), page: 1 })}
                            className="inline-flex items-center gap-1 rounded-sm hover:text-gray-900"
                            title={`Ordenar por ${SORTABLE[def.sort].label}`}
                          >
                            {flexRender(header.column.columnDef.header, header.getContext())}
                            {ind === "asc" ? <ArrowUp className="size-3" aria-hidden="true" /> : ind === "desc" ? <ArrowDown className="size-3" aria-hidden="true" /> : <ArrowUpDown className="size-3 text-gray-400" aria-hidden="true" />}
                          </button>
                        ) : (
                          flexRender(header.column.columnDef.header, header.getContext())
                        )}
                      </TH>
                    );
                  })}
                </tr>
              ))}
            </THead>
            <tbody>
              {table.getRowModel().rows.map((row) => (
                <TR
                  key={row.id}
                  data-selected={row.getIsSelected()}
                  onClick={() => onOpen(row.original.id)}
                  className="cursor-pointer"
                  aria-selected={row.getIsSelected()}
                >
                  {row.getVisibleCells().map((cell) => {
                    const def = COLUMNS.find((c) => c.id === cell.column.id);
                    if (!def || visibility[def.id] === false) return null;
                    return (
                      <TD
                        key={cell.id}
                        style={{ width: def.width, minWidth: def.width, maxWidth: def.width, ...pinStyle(def) }}
                        className={cn(pinClass(def), def.align === "right" && "text-right", def.id === "select" && "cursor-default", def.id === "actions" && "cursor-default")}
                      >
                        {flexRender(cell.column.columnDef.cell, cell.getContext())}
                      </TD>
                    );
                  })}
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}

      {!list.isPending && rows.length > 0 && (
        <Pagination page={params.page} pageSize={params.page_size} total={total} onPageChange={(p) => onParams({ page: p })} />
      )}

      {priorityFor && (
        <PriorityDialog
          open
          onClose={() => setPriorityFor(null)}
          companyId={priorityFor.id}
          companyName={priorityFor.name}
        />
      )}
      <span className="sr-only" aria-live="polite">
        {list.isSuccess ? `${total} empresas` : ""}
      </span>
    </div>
  );
}

function pinClass(def: ColDef): string {
  if (!def.pin) return "";
  return cn("sticky z-[5] bg-white group-hover:bg-gray-50 group-data-[selected=true]:bg-v4-red-tint", def.pin.side === "right" && "border-l border-gray-200 z-[5]");
}

function pinStyle(def: ColDef): React.CSSProperties {
  if (!def.pin) return {};
  return def.pin.side === "left" ? { left: def.pin.offset } : { right: def.pin.offset };
}

function IndeterminateCheckbox({
  checked,
  indeterminate,
  onChange,
  "aria-label": ariaLabel,
}: {
  checked: boolean;
  indeterminate: boolean;
  onChange: (e: unknown) => void;
  "aria-label": string;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = indeterminate && !checked;
  }, [indeterminate, checked]);
  return <Checkbox ref={ref} checked={checked} aria-label={ariaLabel} onChange={onChange as React.ChangeEventHandler<HTMLInputElement>} />;
}

function ColumnsConfig({
  visibility,
  onChange,
  onReset,
}: {
  visibility: VisibilityState;
  onChange: (v: VisibilityState) => void;
  onReset: () => void;
}) {
  return (
    <Popover
      label="Colunas visíveis"
      width={260}
      align="end"
      trigger={({ open, toggle, id }) => (
        <Button variant="secondary" onClick={toggle} aria-expanded={open} aria-controls={open ? id : undefined}>
          <Columns3 className="size-3.5" aria-hidden="true" />
          Colunas
        </Button>
      )}
    >
      <p className="mb-2 text-[12px] text-muted">Empresa e Score ficam sempre visíveis. A escolha é salva neste navegador.</p>
      <ul className="space-y-1.5">
        {COLUMNS.filter((c) => c.configurable).map((c) => (
          <li key={c.id}>
            <label className="flex cursor-pointer items-center gap-2 text-[13px] text-gray-900">
              <Checkbox checked={visibility[c.id] !== false} onChange={(e) => onChange({ ...visibility, [c.id]: e.target.checked })} />
              {c.label}
            </label>
          </li>
        ))}
      </ul>
      <div className="mt-3 flex justify-end border-t border-gray-200 pt-2">
        <Button variant="ghost" size="sm" onClick={onReset}>
          Restaurar padrão
        </Button>
      </div>
    </Popover>
  );
}

function MoreIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <circle cx="5" cy="12" r="1.8" />
      <circle cx="12" cy="12" r="1.8" />
      <circle cx="19" cy="12" r="1.8" />
    </svg>
  );
}
