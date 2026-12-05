"use client";
import { useMemo, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Clipboard, Download, ExternalLink, FileText, MessageSquareText, Pencil, PlusCircle, RefreshCw, X } from "lucide-react";
import { toast } from "sonner";
import { api, download } from "@/lib/api";
import type { CnpjCandidate, CompanyDetail, Evidence, IntelligenceReport } from "@/lib/types";
import { formatCnpj, formatDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Tabs, type TabItem } from "@/components/ui/tabs";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";

import { PriorityDialog } from "../priority-dialog";
import { copyText } from "./copy-button";
import { ExecutiveSummary } from "./summary";
import { CasesTab, CompanyTab, DemandTab, DigitalTab, EvidenceTab, NewsTab } from "./tabs-content";
import { IntelligenceTab, useIntelligence } from "./intelligence-tab";
import { ManualInfoTab } from "./manual-info";
import { HistoryTab } from "./history-tab";
import { processingStatusLabel } from "@/lib/labels";

type TabKey = "empresa" | "digital" | "demanda" | "noticias" | "cases" | "inteligencia" | "manual" | "evidencias" | "historico";

/** Dossiê completo. Usado no painel lateral (Sheet) e na página /empresas/[id]. */
export function DossierView({ companyId, onOpenPage }: { companyId: string; onOpenPage?: () => void }) {
  const [tab, setTab] = useState<TabKey>("empresa");
  const [priorityOpen, setPriorityOpen] = useState(false);
  const qc = useQueryClient();

  const detail = useQuery({
    queryKey: ["company", companyId],
    queryFn: () => api<CompanyDetail>(`/companies/${companyId}`),
  });
  const intel = useIntelligence(companyId);
  const c = detail.data;

  const reprocess = useMutation({
    mutationFn: () => api(`/companies/${companyId}/reprocess`, { method: "POST", body: {} }),
    onSuccess: () => {
      toast.success("Atualização solicitada. As etapas são refeitas em segundo plano.");
      qc.invalidateQueries({ queryKey: ["company", companyId] });
    },
  });

  const tabs: TabItem<TabKey>[] = useMemo(
    () =>
      c
        ? [
            { value: "empresa", label: "Empresa" },
            { value: "digital", label: "Diagnóstico digital" },
            { value: "demanda", label: "Demanda" },
            { value: "noticias", label: "Notícias e vagas", count: c.signals.length },
            { value: "cases", label: "Cases", count: c.case_matches.length },
            { value: "inteligencia", label: "Inteligência comercial" },
            { value: "manual", label: "Informações manuais", count: c.manual_info.length },
            { value: "evidencias", label: "Evidências", count: c.evidence.length },
            { value: "historico", label: "Histórico" },
          ]
        : [],
    [c],
  );

  if (detail.isPending) {
    return <BlockSkeleton lines={12} />;
  }
  if (detail.isError || !c) {
    return (
      <EmptyState
        title="Não foi possível abrir este dossiê"
        description="A empresa pode ter sido removida ou o servidor não respondeu."
        action={
          <Button variant="secondary" onClick={() => detail.refetch()}>
            Tentar novamente
          </Button>
        }
      />
    );
  }

  const pendingCnpj = c.cnpj_candidates.filter((k) => k.status === "pendente");

  return (
    <div className="flex flex-col">
      <div className="space-y-5 p-5">
        {/* Ações rápidas */}
        <div className="flex flex-wrap items-center gap-2 border-b border-gray-200 pb-4">
          <Button variant="secondary" size="sm" onClick={() => void copyContext(companyId)}>
            <Clipboard className="size-3.5" aria-hidden="true" /> Copiar contexto completo
          </Button>
          <Button variant="secondary" size="sm" onClick={() => void copyText(summaryText(c, intel.data ?? null), "Resumo comercial copiado.")}>
            <FileText className="size-3.5" aria-hidden="true" /> Copiar resumo comercial
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={!intel.data?.content?.suggested_opening}
            onClick={() => intel.data?.content?.suggested_opening && void copyText(intel.data.content.suggested_opening, "Sugestão de abertura copiada.")}
          >
            <MessageSquareText className="size-3.5" aria-hidden="true" /> Copiar sugestão de abertura
          </Button>
          {c.website && (
            <a href={c.website} target="_blank" rel="noopener noreferrer" className="inline-flex h-8 items-center gap-2 rounded-md border border-gray-300 bg-white px-3 text-[13px] font-medium text-gray-900 hover:bg-gray-50">
              <ExternalLink className="size-3.5" aria-hidden="true" /> Abrir site
              <span className="sr-only">(abre em nova aba)</span>
            </a>
          )}
          <Button variant="secondary" size="sm" onClick={() => setTab("manual")}>
            <PlusCircle className="size-3.5" aria-hidden="true" /> Adicionar informação
          </Button>
          <Button variant="secondary" size="sm" loading={reprocess.isPending} onClick={() => reprocess.mutate()}>
            <RefreshCw className="size-3.5" aria-hidden="true" /> Solicitar atualização
          </Button>
          <Button variant="secondary" size="sm" onClick={() => setPriorityOpen(true)}>
            <Pencil className="size-3.5" aria-hidden="true" /> Solicitar prioridade
          </Button>
          <Button variant="secondary" size="sm" onClick={() => void download(`/exports/companies`, { format: "json", ids: c.id }, `${c.name}.json`)}>
            <Download className="size-3.5" aria-hidden="true" /> Exportar JSON
          </Button>
          {onOpenPage && (
            <Link href={`/empresas/${c.id}`} onClick={onOpenPage} className="ml-auto text-[13px] font-medium text-gray-900 underline-offset-2 hover:underline">
              Abrir em página
            </Link>
          )}
        </div>

        {pendingCnpj.length > 0 && <CnpjPending companyId={c.id} candidates={pendingCnpj} />}

        <div className="text-[12.5px] text-gray-700">
          Status: <span className="font-medium text-gray-900">{processingStatusLabel[c.processing_status]}</span> · atualizado em {formatDate(c.updated_at)}
          {c.cnpj && (
            <>
              {" · "}CNPJ <span className="font-mono tabular-nums">{formatCnpj(c.cnpj)}</span>
            </>
          )}
        </div>

        <ExecutiveSummary company={c} report={(intel.data as IntelligenceReport | null) ?? null} />
      </div>

      <div className="sticky top-0 z-10 bg-white px-5">
        <Tabs items={tabs} value={tab} onChange={setTab} label="Seções do dossiê" />
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="p-5">
        {tab === "empresa" && <CompanyTab c={c} />}
        {tab === "digital" && <DigitalTab c={c} />}
        {tab === "demanda" && <DemandTab c={c} />}
        {tab === "noticias" && <NewsTab c={c} />}
        {tab === "cases" && <CasesTab c={c} />}
        {tab === "inteligencia" && <IntelligenceTab companyId={c.id} />}
        {tab === "manual" && <ManualInfoTab c={c} />}
        {tab === "evidencias" && <EvidenceTab evidence={c.evidence as Evidence[]} />}
        {tab === "historico" && <HistoryTab companyId={c.id} />}
      </div>

      <PriorityDialog open={priorityOpen} onClose={() => setPriorityOpen(false)} companyId={c.id} companyName={c.name} />
    </div>
  );
}

async function copyContext(companyId: string) {
  try {
    const ctx = await api<unknown>(`/companies/${companyId}/context`);
    await copyText(JSON.stringify(ctx, null, 2), "Contexto completo copiado (JSON).");
  } catch {
    /* erro já mostrado pelo api() */
  }
}

function summaryText(c: CompanyDetail, r: IntelligenceReport | null): string {
  const lines = [
    `${c.name}${c.segment ? ` — ${c.segment}` : ""}`,
    `Score: ${c.score == null ? "ainda não calculado" : Math.round(c.score)} · Prioridade: ${c.priority ?? "—"} · Completude: ${Math.round(c.completeness * 100)}%`,
    `Oportunidade principal: ${c.primary_opportunity ?? "—"}`,
  ];
  if (r) {
    const hyp = r.content?.hypotheses ?? [];
    if (hyp.length > 0) lines.push("", "Hipóteses (a validar):", ...hyp.map((h) => `- ${h.hypothesis}`));
    if (r.content?.suggested_opening) lines.push("", `Abertura: ${r.content.suggested_opening}`);
  }
  return lines.join("\n");
}

function CnpjPending({ companyId, candidates }: { companyId: string; candidates: CnpjCandidate[] }) {
  const qc = useQueryClient();
  const resolve = useMutation({
    mutationFn: ({ id, action }: { id: number; action: "accept" | "reject" }) =>
      api(`/cnpj-candidates/${id}/resolve`, { method: "POST", body: { action } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["company", companyId] }),
  });
  return (
    <section aria-label="Pendências de CNPJ" className="rounded-md border border-warning-line bg-warning-soft p-3">
      <h3 className="text-[13px] font-semibold text-warning-ink">
        Pendência: confirme o CNPJ ({candidates.length} candidato{candidates.length > 1 ? "s" : ""})
      </h3>
      <ul className="mt-2 divide-y divide-warning-line/60">
        {candidates.map((k) => (
          <li key={k.id} className="flex flex-wrap items-center gap-3 py-2 text-[13px]">
            <div className="min-w-0 flex-1">
              <p className="font-mono tabular-nums text-gray-900">{formatCnpj(k.cnpj)}</p>
              <p className="text-[12.5px] text-gray-800">
                {k.legal_name ?? "Razão social não informada"}
                {k.found_in && k.found_in.length > 0 && ` · encontrado em ${k.found_in.join(", ")}`} · confiança {Math.round(k.confidence * 100)}%
              </p>
            </div>
            <Button variant="primary" size="sm" loading={resolve.isPending} onClick={() => resolve.mutate({ id: k.id, action: "accept" })}>
              <Check className="size-3.5" aria-hidden="true" /> Aceitar
            </Button>
            <Button variant="secondary" size="sm" onClick={() => resolve.mutate({ id: k.id, action: "reject" })}>
              <X className="size-3.5" aria-hidden="true" /> Rejeitar
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}

