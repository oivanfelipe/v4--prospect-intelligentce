"use client";
import { useMemo, useState } from "react";
import { useForm, Controller } from "react-hook-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Dices, Sparkles, Wand2 } from "lucide-react";
import { api } from "@/lib/api";
import type { IntelligenceReport, LabCompare, LabMetrics, LabReviewDimensions, ReviewVerdict, SampleRow, StrategicRule } from "@/lib/types";
import { formatDateTime, formatPercent } from "@/lib/format";
import { reviewVerdictLabel } from "@/lib/labels";
import { Badge, type Tone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Select, Textarea, Input } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { Tabs } from "@/components/ui/tabs";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { cn } from "@/lib/utils";

const SAMPLE_REASON_LABEL: Record<string, string> = {
  amostragem: "Amostragem",
  score_alto: "Score alto",
  baixa_confianca: "Baixa confiança",
  nova_versao: "Nova versão",
};

const DIMENSIONS: { key: keyof LabReviewDimensions; label: string }[] = [
  { key: "elegibilidade", label: "Elegibilidade" },
  { key: "aderencia_segmento", label: "Aderência ao segmento" },
  { key: "oportunidade", label: "Oportunidade" },
  { key: "argumentos", label: "Argumentos" },
  { key: "cases", label: "Cases" },
  { key: "abertura", label: "Abertura" },
  { key: "tom", label: "Tom" },
  { key: "restricoes", label: "Restrições" },
];
const VERDICTS: ReviewVerdict[] = ["aprovada", "parcialmente_aprovada", "reprovada", "nao_avaliada"];
const verdictTone: Record<ReviewVerdict, Tone> = { aprovada: "success", parcialmente_aprovada: "warning", reprovada: "danger", nao_avaliada: "neutral" };
const DRAW_MODES = [
  { value: "random", label: "Aleatória" },
  { value: "segment", label: "Por segmento" },
  { value: "low_confidence", label: "Baixa confiança" },
  { value: "high_score", label: "Score alto" },
  { value: "new_prompt", label: "Novo prompt (ainda não revisadas)" },
];

export function LabAdmin() {
  const [tab, setTab] = useState<"amostras" | "metricas" | "regras">("amostras");
  return (
    <div className="space-y-7 p-6">
      <Tabs
        label="Seções do laboratório"
        value={tab}
        onChange={setTab}
        items={[
          { value: "amostras", label: "Amostras e avaliação" },
          { value: "metricas", label: "Evolução" },
          { value: "regras", label: "Regras estratégicas" },
        ]}
      />
      {tab === "amostras" && <SamplesSection />}
      {tab === "metricas" && <MetricsSection />}
      {tab === "regras" && <RulesSection />}
    </div>
  );
}

function SamplesSection() {
  const qc = useQueryClient();
  const [filters, setFilters] = useState({ status: "", reason: "", segment: "" });
  const [reviewing, setReviewing] = useState<SampleRow | null>(null);
  const samples = useQuery({
    queryKey: ["lab", "samples", filters],
    queryFn: () => api<SampleRow[]>("/lab/samples", { query: filters }),
  });
  const draw = useMutation({
    mutationFn: (body: { mode: string; n: number; segment?: string }) => api<SampleRow[]>("/lab/samples/draw", { method: "POST", body }),
    onSuccess: (rows) => {
      qc.invalidateQueries({ queryKey: ["lab", "samples"] });
      if (rows?.[0]) setReviewing(rows[0]);
    },
  });
  const drawForm = useForm({ defaultValues: { mode: "random", n: 5, segment: "" } });
  const mode = drawForm.watch("mode");

  if (reviewing) {
    return <ReviewScreen sample={reviewing} onBack={() => setReviewing(null)} />;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Motivo">
          {(id) => (
            <Select id={id} value={filters.reason} onChange={(e) => setFilters((f) => ({ ...f, reason: e.target.value }))} placeholder="Todos" className="w-48"
              options={[{ value: "amostragem", label: "Amostragem" }, { value: "score_alto", label: "Score alto" }, { value: "baixa_confianca", label: "Baixa confiança" }, { value: "nova_versao", label: "Nova versão" }]} />
          )}
        </Field>
        <Field label="Status">
          {(id) => (
            <Select id={id} value={filters.status} onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))} placeholder="Todos" className="w-48"
              options={VERDICTS.map((v) => ({ value: v, label: reviewVerdictLabel[v] }))} />
          )}
        </Field>
        <Field label="Segmento">
          {(id) => <Input id={id} value={filters.segment} onChange={(e) => setFilters((f) => ({ ...f, segment: e.target.value }))} className="w-48" />}
        </Field>
        <form
          className="ml-auto flex flex-wrap items-end gap-2 rounded-md border border-gray-200 bg-gray-50 p-3"
          onSubmit={drawForm.handleSubmit((v) => draw.mutate({ mode: v.mode, n: Number(v.n), segment: v.mode === "segment" ? v.segment : undefined }))}
        >
          <Field label="Sortear por">
            {(id) => <Select id={id} {...drawForm.register("mode")} options={DRAW_MODES} className="w-52" />}
          </Field>
          <Field label="Quantidade">
            {(id) => <Input id={id} type="number" min={1} max={50} className="w-20 tabular-nums" {...drawForm.register("n", { valueAsNumber: true })} />}
          </Field>
          {mode === "segment" && (
            <Field label="Segmento">
              {(id) => <Input id={id} className="w-40" {...drawForm.register("segment")} />}
            </Field>
          )}
          <Button type="submit" variant="primary" loading={draw.isPending}>
            <Dices className="size-3.5" aria-hidden="true" /> Sortear amostra
          </Button>
        </form>
      </div>

      {samples.isPending ? (
        <BlockSkeleton lines={6} />
      ) : (samples.data ?? []).length === 0 ? (
        <EmptyState title="Nenhum relatório na amostra" description="Sorteie uma amostra para começar a avaliar a qualidade das análises." />
      ) : (
        <TableWrap className="rounded-md border border-gray-200">
          <DataTable aria-label="Amostras para avaliação">
            <THead>
              <tr>
                <TH>Empresa</TH>
                <TH>Segmento</TH>
                <TH>Motivo</TH>
                <TH className="text-right">Versão</TH>
                <TH>Gerado em</TH>
                <TH>Revisão</TH>
                <TH><span className="sr-only">Ações</span></TH>
              </tr>
            </THead>
            <tbody>
              {samples.data!.map((s) => (
                <TR key={s.report_id}>
                  <TD className="font-medium">{s.company_name}</TD>
                  <TD>{s.segment ?? "—"}</TD>
                  <TD>{SAMPLE_REASON_LABEL[s.reason] ?? s.reason}</TD>
                  <TD className="text-right tabular-nums">v{s.version}</TD>
                  <TD className="whitespace-nowrap">{formatDateTime(s.generated_at)}</TD>
                  <TD><Badge tone={verdictTone[s.status]}>{reviewVerdictLabel[s.status]}</Badge></TD>
                  <TD className="text-right"><Button variant="secondary" size="sm" onClick={() => setReviewing(s)}>Avaliar</Button></TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}
    </div>
  );
}

/** Avaliação lado a lado: relatório à esquerda, formulário à direita. */
function ReviewScreen({ sample, onBack }: { sample: SampleRow; onBack: () => void }) {
  const qc = useQueryClient();
  const report = useQuery({
    queryKey: ["lab", "report", sample.company_id],
    queryFn: () => api<IntelligenceReport>(`/companies/${sample.company_id}/intelligence`),
  });
  const [compareWith, setCompareWith] = useState<string>("");
  const versions = useQuery({
    queryKey: ["lab", "versions", sample.company_id],
    queryFn: () => api<IntelligenceReport[]>(`/companies/${sample.company_id}/intelligence/versions`),
  });
  const otherVersions = (versions.data ?? []).filter((v) => v.id !== sample.report_id);
  const compare = useQuery({
    queryKey: ["lab", "compare", sample.report_id, compareWith],
    queryFn: () => api<LabCompare>(`/lab/reports/${sample.report_id}/compare/${compareWith}`),
    enabled: !!compareWith,
  });

  const form = useForm<{
    dimensions: LabReviewDimensions;
    overall: ReviewVerdict;
    reason: string;
    incorrect_info: string;
    better_argument: string;
    relevant_case: string;
    correction: string;
    ideal_answer: string;
    derived_rule: string;
    context: string;
    create_example: boolean;
  }>({
    defaultValues: {
      dimensions: Object.fromEntries(DIMENSIONS.map((d) => [d.key, "nao_avaliada"])) as unknown as LabReviewDimensions,
      overall: "nao_avaliada",
      reason: "",
      incorrect_info: "",
      better_argument: "",
      relevant_case: "",
      correction: "",
      ideal_answer: "",
      derived_rule: "",
      context: "",
      create_example: false,
    },
  });

  const review = useMutation({
    mutationFn: (v: Record<string, unknown>) => api(`/lab/reports/${sample.report_id}/review`, { method: "POST", body: v }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lab"] }),
  });
  const regenerate = useMutation({
    mutationFn: () => api<IntelligenceReport>(`/lab/reports/${sample.report_id}/regenerate`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lab"] }),
  });

  const r = report.data;
  const reviewedCount = useMemo(() => Object.values(form.watch("dimensions") ?? {}).filter((v) => v !== "nao_avaliada").length, [form]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <button type="button" onClick={onBack} className="text-[12.5px] text-gray-700 hover:text-gray-900 hover:underline">
            ← Voltar para amostras
          </button>
          <h2 className="truncate text-[18px] font-semibold">{sample.company_name} · relatório v{sample.version}</h2>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Select aria-label="Comparar com outra versão" className="w-56" value={compareWith} onChange={(e) => setCompareWith(e.target.value)} placeholder={otherVersions.length ? "Comparar com…" : "Sem outras versões"} disabled={otherVersions.length === 0}
            options={otherVersions.map((v) => ({ value: v.id, label: `Versão ${v.version}` }))} />
          <Button variant="secondary" size="sm" loading={regenerate.isPending} onClick={() => regenerate.mutate()}>
            <Wand2 className="size-3.5" aria-hidden="true" /> Regenerar com correções
          </Button>
        </div>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <section aria-label="Relatório avaliado" className="min-w-0 space-y-4 rounded-md border border-gray-200 p-4">
          {report.isPending ? (
            <BlockSkeleton lines={10} />
          ) : !r ? (
            <EmptyState title="Relatório indisponível" />
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-gray-700">
                <Badge tone={verdictTone[r.review_status]}>Revisão automática: {reviewVerdictLabel[r.review_status]}</Badge>
                <span className="font-mono">{r.model}</span>
              </div>
              <p className="text-[13.5px] leading-6">{r.output.summary}</p>
              <div>
                <h3 className="text-[13px] font-semibold">Hipóteses</h3>
                <ul className="list-disc pl-4 text-[13px] space-y-1">{r.output.hypotheses.map((h) => <li key={h.text}>{h.text}</li>)}</ul>
              </div>
              <div>
                <h3 className="text-[13px] font-semibold">Argumentos</h3>
                <ul className="list-disc pl-4 text-[13px] space-y-1">{r.output.arguments.map((h) => <li key={h.text}>{h.text}</li>)}</ul>
              </div>
              <div>
                <h3 className="text-[13px] font-semibold">Abertura</h3>
                <p className="text-[13px]">{r.output.opening}</p>
              </div>
              <div>
                <h3 className="text-[13px] font-semibold">Restrições</h3>
                <ul className="list-disc pl-4 text-[13px]">{r.output.restrictions.map((h) => <li key={h}>{h}</li>)}</ul>
              </div>
              {compareWith && compare.data && (
                <div className="rounded-sm bg-gray-50 p-3 text-[12.5px]">
                  <p className="mb-1 font-medium">Diferenças em relação à v{compare.data.b.version}</p>
                  <ul className="space-y-1">
                    {compare.data.changes.map((c) => (
                      <li key={c.section}>
                        <span className="font-medium">{c.section}:</span> <span className="text-danger-ink line-through">{c.before ?? "—"}</span> → <span>{c.after ?? "—"}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </section>

        <form
          aria-label="Formulário de avaliação"
          className="min-w-0 space-y-5 rounded-md border border-gray-200 p-4"
          onSubmit={form.handleSubmit((v) => review.mutate({ ...v, dimensions: v.dimensions, create_example: v.create_example }))}
        >
          <fieldset className="space-y-2">
            <legend className="mb-2 text-[13px] font-semibold">Avaliação por dimensão</legend>
            {DIMENSIONS.map((d) => (
              <div key={d.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3">
                <span className="text-[13px]">{d.label}</span>
                <Controller
                  control={form.control}
                  name={`dimensions.${d.key}`}
                  render={({ field }) => (
                    <div role="radiogroup" aria-label={d.label} className="flex overflow-hidden rounded-md border border-gray-300">
                      {VERDICTS.map((v) => (
                        <label key={v} className={cn("cursor-pointer px-2 py-1 text-[12px] whitespace-nowrap", field.value === v ? "bg-gray-900 text-white" : "bg-white text-gray-800 hover:bg-gray-50")}>
                          <input type="radio" className="sr-only" value={v} checked={field.value === v} onChange={() => field.onChange(v)} />
                          {reviewVerdictLabel[v]}
                        </label>
                      ))}
                    </div>
                  )}
                />
              </div>
            ))}
          </fieldset>

          <Field label="Avaliação geral">
            {(id) => <Select id={id} {...form.register("overall")} options={VERDICTS.map((v) => ({ value: v, label: reviewVerdictLabel[v] }))} />}
          </Field>
          <Field label="Motivo principal">
            {(id) => <Textarea id={id} rows={2} {...form.register("reason")} />}
          </Field>
          <Field label="Informação incorreta" hint="Qual dado do relatório está errado?">
            {(id) => <Textarea id={id} rows={2} {...form.register("incorrect_info")} />}
          </Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Argumento melhor">
              {(id) => <Textarea id={id} rows={2} {...form.register("better_argument")} />}
            </Field>
            <Field label="Case mais relevante">
              {(id) => <Input id={id} {...form.register("relevant_case")} />}
            </Field>
          </div>
          <Field label="Correção">
            {(id) => <Textarea id={id} rows={2} {...form.register("correction")} />}
          </Field>
          <Field label="Resposta ideal">
            {(id) => <Textarea id={id} rows={3} {...form.register("ideal_answer")} />}
          </Field>
          <Field label="Regra derivada" hint="Vira sugestão de regra estratégica para aprovação.">
            {(id) => <Textarea id={id} rows={2} {...form.register("derived_rule")} />}
          </Field>
          <Field label="Contexto de aplicação">
            {(id) => <Input id={id} {...form.register("context")} />}
          </Field>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-gray-200 pt-4">
            <label className="flex items-center gap-2 text-[13px]">
              <Checkbox {...form.register("create_example")} />
              Criar exemplo de aprendizado
            </label>
            <div className="flex items-center gap-3">
              <span className="text-[12px] text-muted tabular-nums">{reviewedCount} de {DIMENSIONS.length} dimensões avaliadas</span>
              <Button type="submit" variant="primary" loading={review.isPending}>Salvar avaliação</Button>
            </div>
          </div>
          {review.isSuccess && <p role="status" className="text-[13px] text-success-ink">Avaliação salva.</p>}
        </form>
      </div>
    </div>
  );
}

function MetricsSection() {
  const q = useQuery({ queryKey: ["lab", "metrics"], queryFn: () => api<LabMetrics>("/lab/metrics") });
  if (q.isPending) return <BlockSkeleton lines={8} />;
  if (q.isError) return <EmptyState title="Não foi possível carregar as métricas" />;
  const m = q.data;
  return (
    <div className="space-y-6">
      {m.sample_warning && (
        <p role="note" className="flex items-start gap-2 rounded-md border border-warning-line bg-warning-soft px-3 py-2.5 text-[13px] text-warning-ink">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          Amostra pequena ({m.total_reviewed} avaliações). Os percentuais oscilam muito; não tome decisões de qualidade com base nisso ainda.
        </p>
      )}
      <div className="grid gap-7 xl:grid-cols-2">
        <Section title="Aprovação por dimensão">
          <TableWrap className="rounded-md border border-gray-200">
            <DataTable aria-label="Aprovação por dimensão">
              <THead><tr><TH>Dimensão</TH><TH className="text-right">Aprovação</TH><TH className="text-right">Avaliações</TH></tr></THead>
              <tbody>
                {m.by_dimension.map((d) => (
                  <TR key={d.dimension}><TD>{d.dimension}</TD><TD className="text-right tabular-nums">{formatPercent(d.approval_rate)}</TD><TD className="text-right tabular-nums">{d.reviewed}</TD></TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        </Section>
        <Section title="Aprovação por versão">
          <TableWrap className="rounded-md border border-gray-200">
            <DataTable aria-label="Aprovação por versão">
              <THead><tr><TH>Versão</TH><TH className="text-right">Aprovação</TH><TH className="text-right">Avaliações</TH></tr></THead>
              <tbody>
                {m.by_version.map((d) => (
                  <TR key={d.version}><TD>v{d.version}</TD><TD className="text-right tabular-nums">{formatPercent(d.approval_rate)}</TD><TD className="text-right tabular-nums">{d.reviewed}</TD></TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        </Section>
      </div>
      <Section title="Motivos recorrentes">
        <ol className="divide-y divide-gray-200 border-y border-gray-200 text-[13px]">
          {m.recurring_reasons.map((r) => (
            <li key={r.reason} className="flex justify-between py-2"><span>{r.reason}</span><span className="font-mono tabular-nums">{r.count}</span></li>
          ))}
        </ol>
      </Section>
    </div>
  );
}

function RulesSection() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["lab", "rules"], queryFn: () => api<StrategicRule[]>("/lab/rules") });
  const suggest = useMutation({
    mutationFn: () => api("/lab/rules/suggest", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lab", "rules"] }),
  });
  const patch = useMutation({
    mutationFn: (p: { id: number; status: StrategicRule["status"] }) => api(`/lab/rules/${p.id}`, { method: "PATCH", body: { status: p.status } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["lab", "rules"] }),
  });
  const rules = q.data ?? [];
  return (
    <Section
      title="Regras estratégicas"
      description="Sugeridas pela IA a partir das avaliações. Só regras ativas entram nos relatórios; sugeridas exigem aprovação humana."
      actions={
        <Button variant="secondary" size="sm" loading={suggest.isPending} onClick={() => suggest.mutate()}>
          <Sparkles className="size-3.5" aria-hidden="true" /> Sugerir regras
        </Button>
      }
    >
      {q.isPending ? (
        <BlockSkeleton lines={4} />
      ) : rules.length === 0 ? (
        <EmptyState title="Nenhuma regra ainda" description="Avalie amostras e use Sugerir regras para gerar propostas." />
      ) : (
        <ul className="divide-y divide-gray-200 border-y border-gray-200">
          {rules.map((r) => (
            <li key={r.id} className="grid gap-2 py-3 md:grid-cols-[minmax(0,1fr)_auto]">
              <div>
                <p className="text-[13.5px] text-gray-900">{r.text}</p>
                <p className="text-[12px] text-muted">Baseada em {r.source_reports} avaliação(ões) · criada em {formatDateTime(r.created_at)}</p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={r.status === "ativa" ? "success" : r.status === "sugerida" ? "warning" : "neutral"}>{r.status === "ativa" ? "Ativa" : r.status === "sugerida" ? "Sugerida" : "Inativa"}</Badge>
                {r.status === "sugerida" && <Button variant="primary" size="sm" onClick={() => patch.mutate({ id: r.id, status: "ativa" })}>Aprovar</Button>}
                {r.status === "ativa" && <Button variant="secondary" size="sm" onClick={() => patch.mutate({ id: r.id, status: "inativa" })}>Desativar</Button>}
                {r.status === "inativa" && <Button variant="secondary" size="sm" onClick={() => patch.mutate({ id: r.id, status: "ativa" })}>Reativar</Button>}
              </div>
            </li>
          ))}
        </ul>
      )}
    </Section>
  );
}
