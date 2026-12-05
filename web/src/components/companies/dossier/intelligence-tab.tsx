"use client";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertOctagon, RefreshCw } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { IntelligenceReport, ReviewVerdict } from "@/lib/types";
import { reviewVerdictLabel } from "@/lib/labels";
import { formatDateTime } from "@/lib/format";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Section } from "@/components/ui/page-header";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { CopyButton } from "./copy-button";

const verdictTone: Record<ReviewVerdict, Tone> = {
  aprovada: "success",
  parcialmente_aprovada: "warning",
  reprovada: "danger",
  nao_avaliada: "neutral",
};

export function useIntelligence(companyId: string) {
  return useQuery({
    queryKey: ["company", companyId, "intelligence"],
    queryFn: async () => {
      try {
        return await api<IntelligenceReport>(`/companies/${companyId}/intelligence`, { silent: true });
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
    },
  });
}

/** Inteligência comercial: hipóteses, argumentos, perguntas e mensagem. Aviso se reprovada na revisão. */
export function IntelligenceTab({ companyId }: { companyId: string }) {
  const q = useIntelligence(companyId);
  const qc = useQueryClient();
  const regen = useMutation({
    mutationFn: () => api(`/companies/${companyId}/intelligence/regenerate`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["company", companyId] }),
  });

  if (q.isPending) return <BlockSkeleton lines={6} />;
  if (q.isError) return <EmptyState title="Não foi possível carregar a inteligência" action={<Button onClick={() => q.refetch()}>Tentar novamente</Button>} />;

  const regenButton = (
    <Button variant="secondary" size="sm" loading={regen.isPending} onClick={() => regen.mutate()}>
      <RefreshCw className="size-3.5" aria-hidden="true" />
      Solicitar nova geração
    </Button>
  );

  const r = q.data;
  if (!r) {
    return (
      <EmptyState
        title="Inteligência comercial ainda não gerada"
        description="Ela é gerada uma vez por empresa, depois que os dados determinísticos estão prontos."
        action={regenButton}
      />
    );
  }
  const o = r.output;

  return (
    <div className="space-y-7">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-gray-800">
          <Badge tone={verdictTone[r.review_status]}>Revisão: {reviewVerdictLabel[r.review_status]}</Badge>
          <span className="text-gray-700">
            Versão {r.version} · modelo <span className="font-mono text-[12px]">{r.model}</span> · gerada em {formatDateTime(r.generated_at)}
          </span>
        </div>
        {regenButton}
      </header>

      {r.review_status === "reprovada" && (
        <div role="alert" className="flex items-start gap-2 rounded-md border border-danger-line bg-danger-soft px-3 py-2.5 text-[13px] text-danger-ink">
          <AlertOctagon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          <div>
            <p className="font-medium">Esta inteligência foi reprovada na revisão. Não use o texto sem ajustes.</p>
            {r.review_failed_reason && <p className="mt-0.5">Motivo: {r.review_failed_reason}</p>}
          </div>
        </div>
      )}

      <Section title="Resumo">
        <p className="text-[14px] leading-6 text-gray-900">{o.summary}</p>
      </Section>

      <div className="grid gap-7 lg:grid-cols-2">
        <Section title="Hipóteses" description="Hipótese não é fato. Valide antes de afirmar.">
          <ul className="space-y-2.5">
            {o.hypotheses.map((h) => (
              <li key={h.text} className="text-[13px]">
                <p className="text-gray-900">{h.text}</p>
                <p className="text-[12px] text-muted">
                  Base: {h.basis} · confiança {h.confidence}
                </p>
              </li>
            ))}
          </ul>
        </Section>
        <Section title="Argumentos">
          <ul className="space-y-2.5">
            {o.arguments.map((a) => (
              <li key={a.text} className="text-[13px]">
                <p className="text-gray-900">{a.text}</p>
                <p className="text-[12px] text-muted">Base: {a.basis}</p>
              </li>
            ))}
          </ul>
        </Section>
      </div>

      <div className="grid gap-7 lg:grid-cols-2">
        <Section title="Soluções sugeridas">
          <ul className="space-y-2 text-[13px]">
            {o.solutions.map((s) => (
              <li key={s.name}>
                <span className="font-medium text-gray-900">{s.name}.</span> <span className="text-gray-800">{s.reason}</span>
              </li>
            ))}
          </ul>
        </Section>
        <Section title="Perguntas de validação" description="Use na primeira conversa para confirmar as hipóteses.">
          <ol className="list-decimal space-y-1.5 pl-5 text-[13px] text-gray-900">
            {o.validation_questions.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ol>
        </Section>
      </div>

      <div className="grid gap-7 xl:grid-cols-2">
        <Section
          title="Abertura sugerida"
          actions={<CopyButton value={o.opening} label="Copiar abertura" />}
        >
          <p className="rounded-md bg-gray-50 p-3 text-[13.5px] leading-6 text-gray-900">{o.opening}</p>
        </Section>
        <Section
          title="Mensagem sugerida"
          description="Rascunho para revisão humana. Nada é enviado automaticamente."
          actions={<CopyButton value={o.suggested_message} label="Copiar mensagem" />}
        >
          <p className="rounded-md bg-gray-50 p-3 text-[13.5px] leading-6 whitespace-pre-line text-gray-900">{o.suggested_message}</p>
        </Section>
      </div>

      <div className="grid gap-7 lg:grid-cols-3">
        <Section title="Desconhecidos" description="O que ainda não sabemos.">
          <ul className="list-disc space-y-1 pl-4 text-[13px]">{o.unknowns.map((u) => <li key={u}>{u}</li>)}</ul>
        </Section>
        <Section title="Restrições">
          <ul className="list-disc space-y-1 pl-4 text-[13px]">{o.restrictions.map((u) => <li key={u}>{u}</li>)}</ul>
        </Section>
        <Section title="Fontes">
          <ul className="space-y-1 text-[13px]">
            {o.sources.map((s) => (
              <li key={s.label}>
                {s.url ? (
                  <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-gray-900 underline-offset-2 hover:underline">
                    {s.label}
                    <span className="sr-only"> (abre em nova aba)</span>
                  </a>
                ) : (
                  s.label
                )}
              </li>
            ))}
          </ul>
        </Section>
      </div>
    </div>
  );
}
