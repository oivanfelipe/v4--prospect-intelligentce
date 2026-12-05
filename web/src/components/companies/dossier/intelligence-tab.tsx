"use client";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { IntelligenceReport, ReportReviewStatus } from "@/lib/types";
import { confidenceLabel, reportReviewLabel } from "@/lib/labels";
import { formatDateTime } from "@/lib/format";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Section } from "@/components/ui/page-header";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { CopyButton } from "./copy-button";

const reviewTone: Record<ReportReviewStatus, Tone> = {
  aprovada: "success",
  parcialmente_aprovada: "warning",
  reprovada: "danger",
  nao_avaliada: "neutral",
  nao_revisada: "outline",
};

/** Relatório atual da empresa. 404 significa "ainda não gerado" e vira `null`. */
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

/** Inteligência comercial: hipóteses, argumentos, perguntas e abertura. Aviso se reprovada na revisão. */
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
  const o = r.content ?? {};
  const hypotheses = o.hypotheses ?? [];
  const evidence = o.key_evidence ?? [];
  const solutions = o.applicable_solutions ?? [];
  const questions = o.validation_questions ?? [];
  const args = o.commercial_arguments ?? [];
  const unknowns = o.unknown_information ?? [];
  const restrictions = o.restrictions ?? [];
  const sources = o.sources ?? [];
  const cases = o.recommended_cases ?? [];
  const opp = o.primary_opportunity;

  return (
    <div className="space-y-7">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2 text-[13px] text-gray-800">
          <Badge tone={reviewTone[r.review_status] ?? "neutral"}>Revisão: {reportReviewLabel[r.review_status] ?? r.review_status}</Badge>
          <span className="text-gray-700">
            Versão {r.version}
            {r.model && (
              <>
                {" · modelo "}
                <span className="font-mono text-[12px]">{r.model}</span>
              </>
            )}
            {r.created_at && <> · gerada em {formatDateTime(r.created_at)}</>}
            {o.confidence && <> · confiança {confidenceLabel[o.confidence]}</>}
          </span>
        </div>
        {regenButton}
      </header>

      {r.review_status === "nao_revisada" && (
        <p className="rounded-md border border-info-line bg-info-soft px-3 py-2 text-[13px] text-info-ink">
          Esta versão ainda não foi revisada no laboratório. Valide as hipóteses antes de usar com o cliente.
        </p>
      )}
      {r.review_status === "reprovada" && (
        <p role="alert" className="rounded-md border border-danger-line bg-danger-soft px-3 py-2.5 text-[13px] font-medium text-danger-ink">
          Esta inteligência foi reprovada na revisão. Não use o texto sem ajustes.
        </p>
      )}

      {o.company_summary && (
        <Section title="Resumo">
          <p className="text-[14px] leading-6 text-gray-900">{o.company_summary}</p>
          {o.commercial_profile && <p className="mt-2 text-[13px] leading-6 text-gray-800">{o.commercial_profile}</p>}
        </Section>
      )}

      {opp?.title && (
        <Section title="Oportunidade principal">
          <p className="text-[14px] font-medium text-gray-900">{opp.title}</p>
          {opp.rationale && <p className="mt-1 text-[13px] text-gray-800">{opp.rationale}</p>}
        </Section>
      )}

      <div className="grid gap-7 lg:grid-cols-2">
        <Section title="Hipóteses" description="Hipótese não é fato. Valide antes de afirmar.">
          {hypotheses.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma hipótese gerada.</p>
          ) : (
            <ul className="space-y-2.5">
              {hypotheses.map((h, i) => (
                <li key={`${h.hypothesis}-${i}`} className="text-[13px]">
                  <p className="text-gray-900">{h.hypothesis}</p>
                  {h.based_on && <p className="text-[12px] text-muted">Base: {h.based_on}</p>}
                  {h.how_to_validate && <p className="text-[12px] text-muted">Como validar: {h.how_to_validate}</p>}
                </li>
              ))}
            </ul>
          )}
        </Section>
        <Section title="Evidências-chave">
          {evidence.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma evidência destacada.</p>
          ) : (
            <ul className="space-y-2 text-[13px]">
              {evidence.map((e, i) => (
                <li key={`${e.fact}-${i}`}>
                  <p className="text-gray-900">{e.fact}</p>
                  {e.source && <p className="text-[12px] text-muted">Fonte: {e.source}</p>}
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      <div className="grid gap-7 lg:grid-cols-2">
        <Section title="Argumentos comerciais">
          {args.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhum argumento gerado.</p>
          ) : (
            <ul className="list-disc space-y-1.5 pl-4 text-[13px] text-gray-900">
              {args.map((a, i) => (
                <li key={`${a}-${i}`}>{a}</li>
              ))}
            </ul>
          )}
        </Section>
        <Section title="Soluções sugeridas">
          {solutions.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma solução sugerida.</p>
          ) : (
            <ul className="space-y-2 text-[13px]">
              {solutions.map((s, i) => (
                <li key={`${s.solution}-${i}`}>
                  <span className="font-medium text-gray-900">{s.solution}.</span> <span className="text-gray-800">{s.why}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      {cases.length > 0 && (
        <Section title="Cases recomendados" description="Use só se o caso estiver autorizado para o cliente.">
          <ul className="space-y-2 text-[13px]">
            {cases.map((k, i) => (
              <li key={`${k.case_code}-${i}`}>
                <span className="font-medium text-gray-900">{k.case_code || "Case"}.</span> <span className="text-gray-800">{k.why}</span>
                {k.limitations && <p className="text-[12px] text-muted">Limitações: {k.limitations}</p>}
              </li>
            ))}
          </ul>
        </Section>
      )}

      <div className="grid gap-7 xl:grid-cols-2">
        <Section title="Abertura sugerida" actions={o.suggested_opening ? <CopyButton value={o.suggested_opening} label="Copiar abertura" /> : undefined}>
          {o.suggested_opening ? (
            <p className="rounded-md bg-gray-50 p-3 text-[13.5px] leading-6 whitespace-pre-line text-gray-900">{o.suggested_opening}</p>
          ) : (
            <p className="text-[13px] text-gray-700">Sem abertura sugerida.</p>
          )}
          {o.opening_direction && <p className="mt-2 text-[12.5px] text-gray-800">Direção: {o.opening_direction}</p>}
        </Section>
        <Section title="Perguntas de validação" description="Use na primeira conversa para confirmar as hipóteses.">
          {questions.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma pergunta gerada.</p>
          ) : (
            <ol className="list-decimal space-y-1.5 pl-5 text-[13px] text-gray-900">
              {questions.map((p, i) => (
                <li key={`${p}-${i}`}>{p}</li>
              ))}
            </ol>
          )}
        </Section>
      </div>

      <div className="grid gap-7 lg:grid-cols-3">
        <Section title="Desconhecidos" description="O que ainda não sabemos.">
          {unknowns.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nada registrado.</p>
          ) : (
            <ul className="list-disc space-y-1 pl-4 text-[13px]">{unknowns.map((u, i) => <li key={`${u}-${i}`}>{u}</li>)}</ul>
          )}
        </Section>
        <Section title="Restrições">
          {restrictions.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma restrição.</p>
          ) : (
            <ul className="list-disc space-y-1 pl-4 text-[13px]">{restrictions.map((u, i) => <li key={`${u}-${i}`}>{u}</li>)}</ul>
          )}
        </Section>
        <Section title="Fontes">
          {sources.length === 0 ? (
            <p className="text-[13px] text-gray-700">Sem fontes registradas.</p>
          ) : (
            <ul className="space-y-1 text-[13px]">
              {sources.map((s, i) => (
                <li key={`${s}-${i}`}>{s}</li>
              ))}
            </ul>
          )}
        </Section>
      </div>
    </div>
  );
}
