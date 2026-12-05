"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RefreshCw } from "lucide-react";
import { api, download } from "@/lib/api";
import type { CaseRow, CaseSyncRun } from "@/lib/types";
import { formatDateTime, formatInt, formatPct100 } from "@/lib/format";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/overlay";
import { Section } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";

/** Valores de status e validação vêm da planilha; o que não for conhecido aparece como está. */
const statusTone: Record<string, Tone> = { validado: "success", pendente: "warning", rascunho: "neutral" };
const statusLabel = (s: string | null | undefined): string => (s ? (s.charAt(0).toUpperCase() + s.slice(1)).replace(/_/g, " ") : "—");

const runTone: Record<string, Tone> = { ok: "success", erro: "danger", executando: "info" };
const runLabel: Record<string, string> = { ok: "Concluída", erro: "Erro", executando: "Executando" };

function statsText(stats: Record<string, unknown> | null): string {
  if (!stats) return "—";
  const parts = Object.entries(stats).map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`);
  return parts.length ? parts.join(" · ") : "—";
}

export function CasesAdmin() {
  const qc = useQueryClient();
  const [selected, setSelected] = useState<number | null>(null);
  const cases = useQuery({ queryKey: ["cases"], queryFn: () => api<CaseRow[]>("/cases") });
  const runs = useQuery({ queryKey: ["cases", "sync-runs"], queryFn: () => api<CaseSyncRun[]>("/cases/sync-runs") });
  const sync = useMutation({
    mutationFn: () => api<CaseSyncRun>("/cases/sync", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["cases"] });
    },
  });

  return (
    <div className="space-y-7 p-6">
      <Section
        title="Cases de sucesso"
        description="Espelho da planilha de cases. Só cases validados e autorizados aparecem para os operadores."
        actions={
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" onClick={() => void download("/cases/template", {}, "template-cases.xlsx")}>
              <Download className="size-3.5" aria-hidden="true" /> Baixar template
            </Button>
            <Button variant="primary" size="sm" loading={sync.isPending} onClick={() => sync.mutate()}>
              <RefreshCw className="size-3.5" aria-hidden="true" /> Sincronizar agora
            </Button>
          </div>
        }
      >
        {cases.isPending ? (
          <BlockSkeleton lines={6} />
        ) : (cases.data ?? []).length === 0 ? (
          <EmptyState title="Nenhum case importado" description="Baixe o template, preencha os indicadores e sincronize a planilha." />
        ) : (
          <TableWrap className="rounded-md border border-gray-200">
            <DataTable aria-label="Cases">
              <THead>
                <tr>
                  <TH>Nome público</TH>
                  <TH>Cliente (interno)</TH>
                  <TH>Segmento</TH>
                  <TH>Status</TH>
                  <TH>Divulgação</TH>
                  <TH>Fictício</TH>
                  <TH>Atualizado</TH>
                </tr>
              </THead>
              <tbody>
                {cases.data!.map((c) => (
                  <TR key={c.id} className="cursor-pointer" onClick={() => setSelected(c.id)}>
                    <TD className="font-medium">
                      <button type="button" className="text-left hover:underline" onClick={(e) => { e.stopPropagation(); setSelected(c.id); }}>
                        {c.public_name}
                      </button>
                    </TD>
                    <TD className="text-gray-700">{c.client_name ?? "—"}</TD>
                    <TD>{c.segment ?? "—"}</TD>
                    <TD><Badge tone={statusTone[c.status ?? ""] ?? "neutral"}>{statusLabel(c.status)}</Badge></TD>
                    <TD>{c.disclosure_authorized ? "Autorizada" : "Não"}</TD>
                    <TD>{c.is_fictitious ? "Sim" : "Não"}</TD>
                    <TD className="whitespace-nowrap text-gray-700">{formatDateTime(c.updated_at)}</TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        )}
      </Section>

      <Section title="Histórico de sincronizações">
        {runs.isPending ? (
          <BlockSkeleton lines={3} />
        ) : (runs.data ?? []).length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhuma sincronização ainda.</p>
        ) : (
          <TableWrap className="rounded-md border border-gray-200" maxHeight="260px">
            <DataTable aria-label="Histórico de sincronização">
              <THead>
                <tr>
                  <TH>Início</TH>
                  <TH>Término</TH>
                  <TH>Situação</TH>
                  <TH>Origem</TH>
                  <TH>Resumo</TH>
                </tr>
              </THead>
              <tbody>
                {runs.data!.map((r) => (
                  <TR key={r.id}>
                    <TD className="whitespace-nowrap">{formatDateTime(r.started_at)}</TD>
                    <TD className="whitespace-nowrap">{formatDateTime(r.finished_at)}</TD>
                    <TD><Badge tone={runTone[r.status] ?? "neutral"}>{runLabel[r.status] ?? r.status}</Badge></TD>
                    <TD className="text-gray-700">{r.triggered_by ?? "—"}</TD>
                    <TD className="max-w-[360px] truncate text-gray-700" title={statsText(r.stats)}>{statsText(r.stats)}</TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        )}
      </Section>

      <Sheet open={selected !== null} onClose={() => setSelected(null)} title="Detalhe do case" width={720}>
        {selected !== null && <CaseDetailView id={selected} />}
      </Sheet>
    </div>
  );
}

function CaseDetailView({ id }: { id: number }) {
  const q = useQuery({ queryKey: ["cases", id], queryFn: () => api<CaseRow>(`/cases/${id}`) });
  if (q.isPending) return <div className="p-5"><BlockSkeleton lines={6} /></div>;
  if (q.isError) return <EmptyState title="Não foi possível carregar o case" />;
  const c = q.data;
  const metrics = c.metrics ?? [];
  return (
    <div className="space-y-6 p-5 text-[13px]">
      <div className="flex flex-wrap gap-2">
        <Badge tone={statusTone[c.status ?? ""] ?? "neutral"}>{statusLabel(c.status)}</Badge>
        <Badge tone={c.disclosure_authorized ? "info" : "neutral"}>{c.disclosure_authorized ? "Divulgação autorizada" : "Sem divulgação"}</Badge>
        {c.is_fictitious && <Badge tone="warning">Fictício</Badge>}
      </div>
      <Section title="Indicadores" description="Variações são calculadas a partir de antes e depois. Pontos percentuais (pp) para taxas.">
        {metrics.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhum indicador autorizado para exibição.</p>
        ) : (
          <TableWrap className="rounded-md border border-gray-200">
            <DataTable aria-label="Indicadores do case">
              <THead>
                <tr>
                  <TH>Indicador</TH>
                  <TH className="text-right">Antes</TH>
                  <TH className="text-right">Depois</TH>
                  <TH className="text-right">Variação</TH>
                  <TH>Notas</TH>
                </tr>
              </THead>
              <tbody>
                {metrics.map((m) => (
                  <TR key={m.metric_code}>
                    <TD className="font-medium">{m.name}</TD>
                    <TD className="text-right tabular-nums">{m.initial_value ?? "—"} {m.unit ?? ""}</TD>
                    <TD className="text-right tabular-nums">{m.final_value ?? "—"} {m.unit ?? ""}</TD>
                    <TD className="text-right tabular-nums">
                      {m.pct_change != null ? formatPct100(m.pct_change) : m.abs_change != null ? formatInt(m.abs_change) : "—"}
                      {m.pp_change != null && <span className="ml-1 text-gray-700">({m.pp_change.toLocaleString("pt-BR")} pp)</span>}
                    </TD>
                    <TD className="max-w-[220px] text-gray-700">{m.calc_notes ?? m.notes ?? "—"}</TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        )}
      </Section>
      {c.executive_summary && <p className="text-gray-800">{c.executive_summary}</p>}
      {c.main_problem && (
        <p className="text-gray-800">
          <span className="font-medium">Problema:</span> {c.main_problem}
        </p>
      )}
      <p className="text-[12px] text-muted">Atualizado em {formatDateTime(c.updated_at)} · {formatInt(metrics.length)} indicador(es)</p>
    </div>
  );
}
