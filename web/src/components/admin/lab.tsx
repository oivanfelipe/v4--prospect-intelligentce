"use client";
import { useMemo, useState } from "react";
import { useForm, Controller } from "react-hook-form";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { AlertTriangle, Dices, Sparkles, Wand2 } from "lucide-react";
import { api } from "@/lib/api";
import type {
  IntelligenceVersion,
  LabCompare,
  LabMetrics,
  LabReport,
  ReportReviewStatus,
  ReviewVerdict,
  SampleRow,
  StrategicRule,
} from "@/lib/types";
import { formatDateTime, formatPercent } from "@/lib/format";
import { reportReviewLabel, reviewVerdictLabel } from "@/lib/labels";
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

/** Motivos de amostragem gravados em sample_reason (podem vir combinados, separados por vírgula). */
const REASON_LABEL: Record<string, string> = {
  aleatoria: "Aleatória",
  confianca_baixa: "Baixa confiança",
  score_alto: "Score alto",
  nova_versao_prompt: "Nova versão do prompt",
  "sorteio:random": "Sorteio aleatório",
  "sorteio:segment": "Sorteio por segmento",
  "sorteio:low_confidence": "Sorteio: baixa confiança",
  "sorteio:high_score": "Sorteio: score alto",
  "sorteio:new_prompt": "Sorteio: novo prompt",
};
const reasonLabel = (r: string | null | undefined): string =>
  r ? r.split(",").map((x) => REASON_LABEL[x] ?? x).join(" · ") : "—";

/** Dimensões avaliáveis (DIMENSION_FIELDS do backend). */
const DIMENSIONS: { key: string; label: string }[] = [
  { key: "resumo", label: "Resumo" },
  { key: "oportunidade", label: "Oportunidade" },
  { key: "hipoteses", label: "Hipóteses" },
  { key: "evidencias", label: "Evidências" },
  { key: "argumentos", label: "Argumentos" },
  { key: "solucoes", label: "Soluções" },
  { key: "casos", label: "Cases recomendados" },
  { key: "abertura", label: "Abertura" },
  { key: "perguntas", label: "Perguntas de validação" },
  { key: "desconhecidos", label: "Desconhecidos" },
];
const VERDICTS: ReviewVerdict[] = ["aprovada", "parcialmente_aprovada", "reprovada", "nao_avaliada"];
const OVERALL: Exclude<ReviewVerdict, "nao_avaliada">[] = ["aprovada", "parcialmente_aprovada", "reprovada"];
const verdictTone: Record<ReportReviewStatus, Tone> = {
  aprovada: "success",
  parcialmente_aprovada: "warning",
  reprovada: "danger",
  nao_avaliada: "neutral",
  nao_revisada: "outline",
};
const DRAW_MODES = [
  { value: "random", label: "Aleatória" },
  { value: "segment", label: "Por segmento" },
  { value: "low_confidence", label: "Baixa confiança" },
  { value: "high_score", label: "Score alto" },
  { value: "new_prompt", label: "Novo prompt (ainda não revisadas)" },
];
const SAMPLE_STATUS_OPTIONS = (Object.keys(reportReviewLabel) as ReportReviewStatus[])
  .filter((s) => s !== "nao_avaliada")
  .map((s) => ({ value: s, label: reportReviewLabel[s] }));

const text = (v: unknown): string => {
  if (v == null) return "—";
  if (typeof v === "string") return v;
  return JSON.stringify(v);
};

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
    mutationFn: (body: { mode: string; n: number; segment?: string }) =>
      api<{ drawn: number; report_ids: number[] }>("/lab/samples/draw", { method: "POST", body }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["lab", "samples"] });
      toast.success(res.drawn === 0 ? "Nenhum relatório elegível para este sorteio." : `${res.drawn} relatório(s) sorteado(s).`);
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
            <Select
              id={id}
              value={filters.reason}
              onChange={(e) => setFilters((f) => ({ ...f, reason: e.target.value }))}
              placeholder="Todos"
              className="w-56"
              options={[
                { value: "aleatoria", label: "Aleatória" },
                { value: "confianca_baixa", label: "Baixa confiança" },
                { value: "score_alto", label: "Score alto" },
                { value: "nova_versao_prompt", label: "Nova versão do prompt" },
                { value: "sorteio", label: "Sorteio manual" },
              ]}
            />
          )}
        </Field>
        <Field label="Status da revisão">
          {(id) => (
            <Select
              id={id}
              value={filters.status}
              onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))}
              placeholder="Todos"
              className="w-48"
              options={SAMPLE_STATUS_OPTIONS}
            />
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
                  <TD>{reasonLabel(s.sample_reason)}</TD>
                  <TD className="text-right tabular-nums">v{s.version}</TD>
                  <TD className="whitespace-nowrap">{formatDateTime(s.created_at)}</TD>
                  <TD>
                    <Badge tone={verdictTone[s.review_status] ?? "neutral"}>{reportReviewLabel[s.review_status] ?? s.review_status}</Badge>
                  </TD>
                  <TD className="text-right">
                    <Button variant="secondary" size="sm" onClick={() => setReviewing(s)}>Avaliar</Button>
                  </TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}
    </div>
  );
}

type ReviewForm = {
  dimensions: Record<string, ReviewVerdict>;
  overall: "" | (typeof OVERALL)[number];
  reason: string;
  incorrect_info: string;
  better_argument: string;
  relevant_case: string;
  correction: string;
  ideal_answer: string;
  derived_rule: string;
  context: string;
  create_example: boolean;
};

/** Feedback no formato que o serviço de aprendizado lê (chaves em português). */
function feedbackFrom(v: ReviewForm): Record<string, string> {
  const pairs: [string, string][] = [
    ["motivo", v.reason],
    ["informacao_incorreta", v.incorrect_info],
    ["argumento_melhor", v.better_argument],
    ["case_relevante", v.relevant_case],
    ["correcao", v.correction],
    ["resposta_ideal", v.ideal_answer],
  ];
  return Object.fromEntries(pairs.map(([k, x]) => [k, x.trim()]).filter(([, x]) => x));
}

/** Avaliação lado a lado: relatório à esquerda, formulário à direita. */
function ReviewScreen({ sample, onBack }: { sample: SampleRow; onBack: () => void }) {
  const qc = useQueryClient();
  const report = useQuery({
    queryKey: ["lab", "report", sample.report_id],
    queryFn: () => api<LabReport>(`/lab/reports/${sample.report_id}`),
  });
  const [compareWith, setCompareWith] = useState<string>("");
  const versions = useQuery({
    queryKey: ["lab", "versions", sample.company_id],
    queryFn: () => api<IntelligenceVersion[]>(`/companies/${sample.company_id}/intelligence/versions`),
  });
  const otherVersions = (versions.data ?? []).filter((v) => v.report_id !== sample.report_id);
  const compare = useQuery({
    queryKey: ["lab", "compare", sample.report_id, compareWith],
    queryFn: () => api<LabCompare>(`/lab/reports/${sample.report_id}/compare/${compareWith}`),
    enabled: !!compareWith,
  });
  const [lastResult, setLastResult] = useState<{ review_status: string; warnings: string[]; rule_id: number | null; example_id: number | null } | null>(null);

  const form = useForm<ReviewForm>({
    defaultValues: {
      dimensions: Object.fromEntries(DIMENSIONS.map((d) => [d.key, "nao_avaliada"])),
      overall: "",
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
    mutationFn: (v: ReviewForm) =>
      api<{ review_status: string; warnings: string[]; rule_id: number | null; example_id: number | null }>(`/lab/reports/${sample.report_id}/review`, {
        method: "POST",
        body: {
          dimensions: v.dimensions,
          overall: v.overall,
          feedback: feedbackFrom(v),
          derived_rule: v.derived_rule.trim() || null,
          application_context: v.context.trim() || null,
          create_example: v.create_example,
        },
      }),
    onSuccess: (res) => {
      setLastResult(res);
      qc.invalidateQueries({ queryKey: ["lab"] });
    },
  });
  const regenerate = useMutation({
    mutationFn: () =>
      api<{ task_id: number; status: string; parent_report_id: number }>(`/lab/reports/${sample.report_id}/regenerate`, {
        method: "POST",
        body: { feedback: feedbackFrom(form.getValues()) },
      }),
    onSuccess: (res) => {
      toast.success(`Nova versão enfileirada (tarefa #${res.task_id}). Ela aparece em Versões quando o worker terminar.`);
      qc.invalidateQueries({ queryKey: ["lab"] });
    },
  });

  const r = report.data;
  const dims = form.watch("dimensions") ?? {};
  const reviewedCount = Object.values(dims).filter((v) => v !== "nao_avaliada").length;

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
          <Select
            aria-label="Comparar com outra versão"
            className="w-56"
            value={compareWith}
            onChange={(e) => setCompareWith(e.target.value)}
            placeholder={otherVersions.length ? "Comparar com…" : "Sem outras versões"}
            disabled={otherVersions.length === 0}
            options={otherVersions.map((v) => ({ value: String(v.report_id), label: `Versão ${v.version}` }))}
          />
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
            <ReportPreview report={r} />
          )}
          {compareWith && compare.data && (
            <div className="rounded-sm bg-gray-50 p-3 text-[12.5px]">
              <p className="mb-1 font-medium">
                Diferenças em relação à versão {compare.data.b.version}: {compare.data.changed_fields} campo(s)
              </p>
              <ul className="space-y-1.5">
                {Object.entries(compare.data.fields)
                  .filter(([, f]) => f.status === "alterado")
                  .map(([field, f]) => (
                    <li key={field}>
                      <span className="font-mono font-medium">{field}</span>
                      {f.tipo === "lista" ? (
                        <span>
                          {f.adicionados && f.adicionados.length > 0 && <span className="text-success-ink"> + {f.adicionados.map(text).join(" | ")}</span>}
                          {f.removidos && f.removidos.length > 0 && <span className="text-danger-ink"> − {f.removidos.map(text).join(" | ")}</span>}
                        </span>
                      ) : (
                        <span>
                          : <span className="text-danger-ink line-through">{text(f.a) === "—" ? "—" : text(f.a)}</span> → <span>{text(f.b)}</span>
                        </span>
                      )}
                    </li>
                  ))}
              </ul>
              {Object.values(compare.data.fields).every((f) => f.status === "igual") && <p>Sem diferenças nos campos.</p>}
            </div>
          )}
        </section>

        <form
          aria-label="Formulário de avaliação"
          className="min-w-0 space-y-5 rounded-md border border-gray-200 p-4"
          onSubmit={form.handleSubmit((v) => {
            if (!v.overall) {
              toast.error("Escolha a avaliação geral antes de salvar.");
              return;
            }
            review.mutate(v);
          })}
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

          <Field label="Avaliação geral" required>
            {(id) => (
              <Select
                id={id}
                {...form.register("overall")}
                placeholder="Escolha…"
                options={OVERALL.map((v) => ({ value: v, label: reviewVerdictLabel[v] }))}
              />
            )}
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
          {lastResult && (
            <div role="status" className="space-y-1 text-[13px] text-success-ink">
              <p>Avaliação salva. Status do relatório: {reportReviewLabel[lastResult.review_status as ReportReviewStatus] ?? lastResult.review_status}.</p>
              {lastResult.example_id && <p>Exemplo de aprendizado #{lastResult.example_id} criado.</p>}
              {lastResult.rule_id && <p>Regra sugerida #{lastResult.rule_id} aguarda aprovação.</p>}
              {lastResult.warnings.map((w) => (
                <p key={w} className="text-warning-ink">{w}</p>
              ))}
            </div>
          )}
        </form>
      </div>
    </div>
  );
}

function ReportPreview({ report: r }: { report: LabReport }) {
  const c = r.content ?? {};
  const hyp = c.hypotheses ?? [];
  const args = c.commercial_arguments ?? [];
  const restrictions = c.restrictions ?? [];
  const questions = c.validation_questions ?? [];
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 text-[12.5px] text-gray-700">
        <Badge tone={verdictTone[r.review_status] ?? "neutral"}>Revisão: {reportReviewLabel[r.review_status] ?? r.review_status}</Badge>
        {r.model && <span className="font-mono">{r.model}</span>}
        {r.created_at && <span>· {formatDateTime(r.created_at)}</span>}
      </div>
      <p className="text-[13.5px] leading-6">{c.company_summary || "Sem resumo."}</p>
      {c.primary_opportunity?.title && (
        <div>
          <h3 className="text-[13px] font-semibold">Oportunidade principal</h3>
          <p className="text-[13px]">{c.primary_opportunity.title}</p>
        </div>
      )}
      <div>
        <h3 className="text-[13px] font-semibold">Hipóteses</h3>
        {hyp.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhuma.</p>
        ) : (
          <ul className="list-disc space-y-1 pl-4 text-[13px]">{hyp.map((h, i) => <li key={`${h.hypothesis}-${i}`}>{h.hypothesis}</li>)}</ul>
        )}
      </div>
      <div>
        <h3 className="text-[13px] font-semibold">Argumentos</h3>
        {args.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhum.</p>
        ) : (
          <ul className="list-disc space-y-1 pl-4 text-[13px]">{args.map((a, i) => <li key={`${a}-${i}`}>{a}</li>)}</ul>
        )}
      </div>
      <div>
        <h3 className="text-[13px] font-semibold">Abertura</h3>
        <p className="text-[13px]">{c.suggested_opening || "—"}</p>
      </div>
      {questions.length > 0 && (
        <div>
          <h3 className="text-[13px] font-semibold">Perguntas de validação</h3>
          <ul className="list-disc space-y-1 pl-4 text-[13px]">{questions.map((q, i) => <li key={`${q}-${i}`}>{q}</li>)}</ul>
        </div>
      )}
      <div>
        <h3 className="text-[13px] font-semibold">Restrições</h3>
        {restrictions.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhuma.</p>
        ) : (
          <ul className="list-disc pl-4 text-[13px]">{restrictions.map((h, i) => <li key={`${h}-${i}`}>{h}</li>)}</ul>
        )}
      </div>
    </>
  );
}

function MetricsSection() {
  const q = useQuery({ queryKey: ["lab", "metrics"], queryFn: () => api<LabMetrics>("/lab/metrics") });
  const dims = useMemo(() => Object.entries(q.data?.por_dimensao ?? {}), [q.data]);
  if (q.isPending) return <BlockSkeleton lines={8} />;
  if (q.isError) return <EmptyState title="Não foi possível carregar as métricas" />;
  const m = q.data;
  return (
    <div className="space-y-6">
      {m.aviso && (
        <p role="note" className="flex items-start gap-2 rounded-md border border-warning-line bg-warning-soft px-3 py-2.5 text-[13px] text-warning-ink">
          <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
          {m.aviso} Avaliações registradas: {m.total_revisoes}. Os percentuais oscilam muito; não tome decisões de qualidade com base nisso ainda.
        </p>
      )}
      <p className="text-[13px] text-gray-800">
        Taxa de aprovação geral: <span className="font-medium">{formatPercent(m.taxa_aprovacao)}</span> em {m.total_revisoes} revisões.
      </p>
      <div className="grid gap-7 xl:grid-cols-2">
        <Section title="Aprovação por dimensão">
          {dims.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma dimensão avaliada ainda.</p>
          ) : (
            <TableWrap className="rounded-md border border-gray-200">
              <DataTable aria-label="Aprovação por dimensão">
                <THead><tr><TH>Dimensão</TH><TH className="text-right">Aprovação</TH><TH>Veredictos</TH></tr></THead>
                <tbody>
                  {dims.map(([dim, d]) => (
                    <TR key={dim}>
                      <TD>{DIMENSIONS.find((x) => x.key === dim)?.label ?? dim}</TD>
                      <TD className="text-right tabular-nums">{formatPercent(d.taxa_aprovada)}</TD>
                      <TD className="text-[12.5px] text-gray-700">
                        {Object.entries(d.verdicts).map(([k, v]) => `${reviewVerdictLabel[k as ReviewVerdict] ?? k}: ${v}`).join(" · ")}
                      </TD>
                    </TR>
                  ))}
                </tbody>
              </DataTable>
            </TableWrap>
          )}
        </Section>
        <Section title="Aprovação por versão do prompt">
          {Object.keys(m.por_versao_prompt).length === 0 ? (
            <p className="text-[13px] text-gray-700">Sem revisões por versão.</p>
          ) : (
            <TableWrap className="rounded-md border border-gray-200">
              <DataTable aria-label="Aprovação por versão">
                <THead><tr><TH>Prompt</TH><TH className="text-right">Aprovação</TH><TH className="text-right">Revisões</TH></tr></THead>
                <tbody>
                  {Object.entries(m.por_versao_prompt).map(([v, d]) => (
                    <TR key={v}><TD className="font-mono text-[12.5px]">{v}</TD><TD className="text-right tabular-nums">{formatPercent(d.taxa_aprovacao)}</TD><TD className="text-right tabular-nums">{d.total}</TD></TR>
                  ))}
                </tbody>
              </DataTable>
            </TableWrap>
          )}
        </Section>
      </div>
      <Section title="Motivos recorrentes">
        {m.motivos_recorrentes.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhum motivo registrado.</p>
        ) : (
          <ol className="divide-y divide-gray-200 border-y border-gray-200 text-[13px]">
            {m.motivos_recorrentes.map((r) => (
              <li key={r.motivo} className="flex justify-between py-2"><span>{r.motivo}</span><span className="font-mono tabular-nums">{r.ocorrencias}</span></li>
            ))}
          </ol>
        )}
      </Section>
    </div>
  );
}

const RULE_TONE: Record<StrategicRule["status"], Tone> = { ativa: "success", sugerida: "warning", inativa: "neutral" };
const RULE_LABEL: Record<StrategicRule["status"], string> = { ativa: "Ativa", sugerida: "Sugerida", inativa: "Inativa" };

function RulesSection() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["lab", "rules"], queryFn: () => api<StrategicRule[]>("/lab/rules") });
  const suggest = useMutation({
    mutationFn: () => api<StrategicRule[]>("/lab/rules/suggest", { method: "POST" }),
    onSuccess: (rules) => {
      qc.invalidateQueries({ queryKey: ["lab", "rules"] });
      toast.success(rules.length ? `${rules.length} regra(s) sugerida(s).` : "Nenhuma regra nova sugerida.");
    },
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
                <p className="text-[13.5px] font-medium text-gray-900">{r.title}</p>
                <p className="text-[13px] text-gray-800">{r.rule}</p>
                <p className="text-[12px] text-muted">
                  {r.segments.length ? `Segmentos: ${r.segments.join(", ")} · ` : ""}
                  {r.context ? `Contexto: ${r.context} · ` : ""}
                  {r.origin ? `Origem: ${r.origin}` : ""}
                  {r.approved_at ? ` · aprovada em ${formatDateTime(r.approved_at)}` : ""}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge tone={RULE_TONE[r.status]}>{RULE_LABEL[r.status]}</Badge>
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
