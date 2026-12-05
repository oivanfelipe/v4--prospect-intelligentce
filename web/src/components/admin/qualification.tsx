"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { FinancialStatus, Page, SegmentReference, TicketPotential } from "@/lib/types";
import { financialStatusLabel, ticketLabel } from "@/lib/labels";
import { formatBRL } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/overlay";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { MapSettingCard, SettingsCard, type SettingField } from "./settings-card";
import { useSettings, num } from "./shared";

export function QualificationAdmin() {
  const settings = useSettings();
  const s = settings.data;
  if (settings.isPending || !s) return <div className="p-6"><BlockSkeleton lines={12} /></div>;

  const financialOptions = (Object.keys(financialStatusLabel) as FinancialStatus[]).map((f) => ({ value: f, label: financialStatusLabel[f] }));
  const rules: SettingField[] = [
    {
      key: "qualification.min_monthly_revenue",
      label: "Faturamento mínimo mensal de referência (R$)",
      type: "number",
      value: num(s["qualification.min_monthly_revenue"]),
      help: "Abaixo disso, a empresa é inelegível quando o faturamento for confirmado.",
      min: 0,
      step: 1000,
    },
    {
      key: "qualification.mei_policy",
      label: "Política para MEI",
      type: "select",
      value: String(s["qualification.mei_policy"] ?? "inelegivel_confirmado"),
      options: financialOptions,
    },
    {
      key: "qualification.inactive_policy",
      label: "Política para empresa inativa na Receita",
      type: "select",
      value: String(s["qualification.inactive_policy"] ?? "inelegivel_confirmado"),
      options: financialOptions,
    },
    {
      key: "qualification.probably_ineligible_policy",
      label: "Provável inelegível",
      type: "select",
      value: String(s["qualification.probably_ineligible_policy"] ?? "suspender"),
      options: [
        { value: "suspender", label: "Suspender para revisão" },
        { value: "revisar", label: "Revisar" },
        { value: "continuar", label: "Continuar processando" },
      ],
      help: "Suspensa não vira prioridade até um humano revisar.",
    },
  ];
  const priorityBands = (s["score.priority_bands"] ?? {}) as Record<string, number>;
  const maturityPoints = (s["score.maturity_points"] ?? {}) as Record<string, number>;
  const weights = (s["score.weights"] ?? {}) as Record<string, number>;

  return (
    <div className="space-y-7 p-6">
      <div className="grid gap-7 xl:grid-cols-2">
        <Section title="Regras de elegibilidade" description="Aplicadas pelo estágio de qualificação financeira. Desconhecido não elimina a empresa.">
          <SettingsCard fields={rules} />
        </Section>
        <Section title="Pontos de maturidade digital" description="Fração do peso de maturidade para cada nível (N0–N4), entre 0 e 1.">
          <MapSettingCard
            settingKey="score.maturity_points"
            entries={MATURITY.map((n) => ({ key: String(n), label: `Nível N${n}` }))}
            value={maturityPoints}
            step={0.05}
            min={0}
            max={1}
          />
        </Section>
      </div>
      <div className="grid gap-7 xl:grid-cols-2">
        <Section title="Pesos do score" description="A soma precisa dar exatamente 100.">
          <MapSettingCard
            settingKey="score.weights"
            entries={CRITERIA.map((c) => ({ key: c.key, label: c.label }))}
            value={weights}
            min={0}
            max={100}
            requiredSum={100}
          />
        </Section>
        <Section title="Bandas de prioridade A, B e C" description="Score mínimo para cada banda. Abaixo de C, a prioridade é D.">
          <MapSettingCard
            settingKey="score.priority_bands"
            entries={[
              { key: "A", label: "Banda A: score a partir de" },
              { key: "B", label: "Banda B: score a partir de" },
              { key: "C", label: "Banda C: score a partir de" },
            ]}
            value={priorityBands}
            min={0}
            max={100}
            help="Deve respeitar A ≥ B ≥ C."
          />
        </Section>
      </div>
      <SegmentReferences />
    </div>
  );
}

const MATURITY = [0, 1, 2, 3, 4] as const;
const CRITERIA: { key: string; label: string }[] = [
  { key: "financeiro", label: "Elegibilidade financeira" },
  { key: "ticket", label: "Ticket" },
  { key: "maturidade", label: "Maturidade digital" },
  { key: "icp", label: "ICP (critérios do cadastro)" },
  { key: "case", label: "Cases compatíveis" },
  { key: "momento", label: "Momento (notícias e vagas)" },
];

const refSchema = z.object({
  segment: z.string().trim().min(2, "Informe o segmento."),
  subsegment: z.string().trim().max(120).optional(),
  business_model: z.enum(["", "B2B", "B2C", "B2B2C"]).optional(),
  ticket_potential: z.enum(["muito_alto", "alto", "medio", "baixo"]),
  ticket_min: z.coerce.number().min(0, "Não pode ser negativo.").optional(),
  ticket_max: z.coerce.number().min(0, "Não pode ser negativo.").optional(),
  keywords: z.string().optional(),
  cnae_prefixes: z.string().optional(),
  characteristics: z.string().trim().max(1000).optional(),
  arguments: z.string().trim().max(1000).optional(),
  solutions: z.string().trim().max(1000).optional(),
});
type RefValues = z.infer<typeof refSchema>;

const csv = (v?: string): string[] => (v ?? "").split(",").map((x) => x.trim()).filter(Boolean);

function SegmentReferences() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["segment-references"], queryFn: () => api<Page<SegmentReference>>("/segment-references", { query: { page_size: 200 } }) });
  const [editing, setEditing] = useState<SegmentReference | "new" | null>(null);
  const [deleting, setDeleting] = useState<SegmentReference | null>(null);

  const remove = useMutation({
    mutationFn: (id: number) => api(`/segment-references/${id}`, { method: "DELETE" }),
    onSuccess: () => {
      setDeleting(null);
      qc.invalidateQueries({ queryKey: ["segment-references"] });
    },
  });

  return (
    <Section
      title="Referências de ticket por segmento"
      description="Faixa de ticket típica por segmento. Usada quando não há dado da empresa. Editável apenas por administradores."
      actions={
        <Button variant="primary" size="sm" onClick={() => setEditing("new")}>
          <Plus className="size-3.5" aria-hidden="true" /> Nova referência
        </Button>
      }
    >
      {q.isPending ? (
        <BlockSkeleton lines={4} />
      ) : (q.data?.items ?? []).length === 0 ? (
        <EmptyState title="Nenhuma referência cadastrada" description="Cadastre o ticket típico dos segmentos que você prospecta." />
      ) : (
        <TableWrap className="rounded-md border border-gray-200">
          <DataTable aria-label="Referências de ticket por segmento">
            <THead>
              <tr>
                <TH>Segmento</TH>
                <TH>Potencial</TH>
                <TH className="text-right">Ticket mínimo</TH>
                <TH className="text-right">Ticket máximo</TH>
                <TH>Palavras-chave</TH>
                <TH><span className="sr-only">Ações</span></TH>
              </tr>
            </THead>
            <tbody>
              {q.data!.items.map((r) => (
                <TR key={r.id}>
                  <TD className="font-medium">
                    {r.segment}
                    {r.subsegment && <span className="text-gray-700"> · {r.subsegment}</span>}
                  </TD>
                  <TD>{ticketLabel[r.ticket_potential]}</TD>
                  <TD className="text-right tabular-nums">{formatBRL(r.ticket_min)}</TD>
                  <TD className="text-right tabular-nums">{formatBRL(r.ticket_max)}</TD>
                  <TD className="max-w-[260px] truncate text-gray-700">{r.keywords.join(", ") || "—"}</TD>
                  <TD className="text-right whitespace-nowrap">
                    <Button variant="ghost" size="sm" onClick={() => setEditing(r)} aria-label={`Editar ${r.segment}`}>
                      <Pencil className="size-3.5" aria-hidden="true" />
                    </Button>
                    <Button variant="ghost" size="sm" onClick={() => setDeleting(r)} aria-label={`Excluir ${r.segment}`}>
                      <Trash2 className="size-3.5" aria-hidden="true" />
                    </Button>
                  </TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}
      <SegmentDialog target={editing} onClose={() => setEditing(null)} />
      <ConfirmDialog
        open={!!deleting}
        onClose={() => setDeleting(null)}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
        loading={remove.isPending}
        danger
        title="Excluir referência?"
        confirmLabel="Excluir"
        description={<>A referência de <span className="font-medium">{deleting?.segment}</span> deixa de ser usada no cálculo de ticket.</>}
      />
    </Section>
  );
}

function SegmentDialog({ target, onClose }: { target: SegmentReference | "new" | null; onClose: () => void }) {
  const qc = useQueryClient();
  const current = target && target !== "new" ? target : null;
  const form = useForm<RefValues>({
    resolver: zodResolver(refSchema),
    values: current
      ? {
          segment: current.segment,
          subsegment: current.subsegment ?? "",
          business_model: (current.business_model ?? "") as RefValues["business_model"],
          ticket_potential: current.ticket_potential,
          ticket_min: current.ticket_min ?? undefined,
          ticket_max: current.ticket_max ?? undefined,
          keywords: current.keywords.join(", "),
          cnae_prefixes: current.cnae_prefixes.join(", "),
          characteristics: current.characteristics ?? "",
          arguments: current.arguments ?? "",
          solutions: current.solutions ?? "",
        }
      : { segment: "", subsegment: "", business_model: "", ticket_potential: "medio", ticket_min: undefined, ticket_max: undefined, keywords: "", cnae_prefixes: "", characteristics: "", arguments: "", solutions: "" },
  });
  const save = useMutation({
    mutationFn: (v: RefValues) => {
      const body = {
        segment: v.segment,
        subsegment: v.subsegment || null,
        business_model: v.business_model || null,
        ticket_potential: v.ticket_potential,
        ticket_min: v.ticket_min ?? null,
        ticket_max: v.ticket_max ?? null,
        keywords: csv(v.keywords),
        cnae_prefixes: csv(v.cnae_prefixes),
        characteristics: v.characteristics || null,
        arguments: v.arguments || null,
        solutions: v.solutions || null,
      };
      return current ? api(`/segment-references/${current.id}`, { method: "PATCH", body }) : api("/segment-references", { method: "POST", body });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["segment-references"] });
      onClose();
    },
  });
  const err = form.formState.errors;
  return (
    <Dialog
      open={!!target}
      onClose={onClose}
      title={current ? "Editar referência" : "Nova referência de ticket"}
      width={560}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button variant="primary" loading={save.isPending} onClick={form.handleSubmit((v) => save.mutate(v))}>Salvar</Button>
        </>
      }
    >
      <form className="grid gap-3 sm:grid-cols-2" noValidate>
        <Field label="Segmento" required error={err.segment?.message}>
          {(id) => <Input id={id} {...form.register("segment")} />}
        </Field>
        <Field label="Subsegmento">
          {(id) => <Input id={id} {...form.register("subsegment")} />}
        </Field>
        <Field label="Potencial de ticket" required>
          {(id) => (
            <Select
              id={id}
              {...form.register("ticket_potential")}
              options={(["muito_alto", "alto", "medio", "baixo"] as Exclude<TicketPotential, "indeterminado">[]).map((t) => ({ value: t, label: ticketLabel[t] }))}
            />
          )}
        </Field>
        <Field label="Modelo de negócio">
          {(id) => (
            <Select
              id={id}
              {...form.register("business_model")}
              placeholder="Qualquer"
              options={[
                { value: "B2B", label: "B2B" },
                { value: "B2C", label: "B2C" },
                { value: "B2B2C", label: "B2B2C" },
              ]}
            />
          )}
        </Field>
        <Field label="Ticket mínimo (R$)" error={err.ticket_min?.message}>
          {(id) => <Input id={id} type="number" min={0} className="tabular-nums" {...form.register("ticket_min")} />}
        </Field>
        <Field label="Ticket máximo (R$)" error={err.ticket_max?.message}>
          {(id) => <Input id={id} type="number" min={0} className="tabular-nums" {...form.register("ticket_max")} />}
        </Field>
        <Field label="Palavras-chave" hint="Separadas por vírgula." className="sm:col-span-2">
          {(id) => <Input id={id} {...form.register("keywords")} />}
        </Field>
        <Field label="Prefixos CNAE" hint="Separados por vírgula. Ex.: 4120, 4211." className="sm:col-span-2">
          {(id) => <Input id={id} {...form.register("cnae_prefixes")} />}
        </Field>
        <Field label="Características" className="sm:col-span-2">
          {(id) => <Textarea id={id} rows={2} {...form.register("characteristics")} />}
        </Field>
        <Field label="Argumentos" className="sm:col-span-2">
          {(id) => <Textarea id={id} rows={2} {...form.register("arguments")} />}
        </Field>
        <Field label="Soluções" className="sm:col-span-2">
          {(id) => <Textarea id={id} rows={2} {...form.register("solutions")} />}
        </Field>
      </form>
    </Dialog>
  );
}
