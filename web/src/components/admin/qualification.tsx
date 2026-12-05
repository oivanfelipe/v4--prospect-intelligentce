"use client";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import type { SegmentReference, TicketPotential } from "@/lib/types";
import { ticketLabel } from "@/lib/labels";
import { formatBRL } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/overlay";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { Badge } from "@/components/ui/badge";
import { SettingsCard, type SettingField } from "./settings-card";
import { useSettings, num } from "./shared";
import { cn } from "@/lib/utils";

/** Pesos do score: a soma precisa ser exatamente 100 para salvar. */
const WEIGHTS: { key: string; label: string }[] = [
  { key: "score.peso_elegibilidade", label: "Elegibilidade" },
  { key: "score.peso_ticket", label: "Ticket" },
  { key: "score.peso_maturidade", label: "Maturidade digital" },
  { key: "score.peso_cases", label: "Cases compatíveis" },
  { key: "score.peso_sinais", label: "Sinais públicos (notícias, vagas)" },
  { key: "score.peso_demanda", label: "Demanda de busca" },
  { key: "score.peso_informacao_manual", label: "Informação manual verificada" },
];

export function QualificationAdmin() {
  const settings = useSettings();
  const s = settings.data;
  if (settings.isPending || !s) return <div className="p-6"><BlockSkeleton lines={12} /></div>;

  const rules: SettingField[] = [
    { key: "qualificacao.faturamento_minimo_mensal", label: "Faturamento mínimo mensal (R$)", type: "number", value: num(s["qualificacao.faturamento_minimo_mensal"]), help: "Abaixo disso, a empresa é inelegível quando o valor for confirmado.", min: 0, step: 1000 },
    { key: "qualificacao.politica_mei", label: "MEI é inelegível", type: "bool", value: s["qualificacao.politica_mei"] !== false, help: "Desligue só se a equipe tiver regra específica para MEI." },
    { key: "qualificacao.politica_inativa", label: "Empresa inativa na Receita é inelegível", type: "bool", value: s["qualificacao.politica_inativa"] !== false },
    { key: "qualificacao.suspender_provavel_inelegivel", label: "Suspender provável inelegível para revisão", type: "bool", value: s["qualificacao.suspender_provavel_inelegivel"] !== false, help: "Não vira prioridade até um humano revisar." },
  ];
  const bands: SettingField[] = [
    { key: "score.banda_a_minimo", label: "Banda A: score a partir de", type: "number", value: num(s["score.banda_a_minimo"], 75), min: 0, max: 100 },
    { key: "score.banda_b_minimo", label: "Banda B: score a partir de", type: "number", value: num(s["score.banda_b_minimo"], 50), min: 0, max: 100 },
    { key: "score.banda_c_minimo", label: "Banda C: score a partir de (abaixo, D)", type: "number", value: num(s["score.banda_c_minimo"], 30), min: 0, max: 100 },
  ];
  const maturity: SettingField[] = [1, 2, 3, 4].map((n) => ({
    key: `maturidade.pontos_n${n}`,
    label: `Pontos para N${n}`,
    type: "number" as const,
    value: num(s[`maturidade.pontos_n${n}`], n * 5),
    min: 0,
    max: 20,
  }));

  return (
    <div className="space-y-7 p-6">
      <div className="grid gap-7 xl:grid-cols-2">
        <Section title="Regras de elegibilidade" description="Aplicadas pelo estágio de qualificação financeira. Desconhecido não elimina a empresa.">
          <SettingsCard fields={rules} />
        </Section>
        <Section title="Pontos de maturidade digital" description="Quanto cada nível soma à maturidade (N0–N4).">
          <SettingsCard fields={maturity} columns={2} />
        </Section>
      </div>
      <div className="grid gap-7 xl:grid-cols-2">
        <WeightsForm settings={s} />
        <Section title="Bandas de prioridade A, B, C e D" description="A banda define a prioridade a partir do score final.">
          <SettingsCard fields={bands} columns={2} />
        </Section>
      </div>
      <SegmentReferences />
    </div>
  );
}

function WeightsForm({ settings }: { settings: Record<string, unknown> }) {
  const qc = useQueryClient();
  const initial = Object.fromEntries(WEIGHTS.map((w) => [w.key, num(settings[w.key], 0)]));
  const form = useForm<Record<string, number>>({ defaultValues: initial });
  const values = form.watch();
  const total = useMemo(() => WEIGHTS.reduce((acc, w) => acc + num(values[w.key], 0), 0), [values]);
  const ok = total === 100;

  const save = useMutation({
    mutationFn: async (v: Record<string, number>) => {
      for (const w of WEIGHTS) await api("/settings", { method: "PUT", body: { key: w.key, value: v[w.key] } });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }),
  });

  return (
    <Section title="Pesos do score" description="A soma precisa dar exatamente 100.">
      <form className="space-y-3" onSubmit={form.handleSubmit((v) => ok && save.mutate(v))} noValidate>
        <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
          {WEIGHTS.map((w) => (
            <Field key={w.key} label={w.label}>
              {(id) => <Input id={id} type="number" min={0} max={100} className="tabular-nums" {...form.register(w.key, { valueAsNumber: true })} />}
            </Field>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Badge tone={ok ? "success" : "danger"}>Soma: {total} / 100</Badge>
          {!ok && (
            <span role="alert" className="text-[13px] text-danger-ink">
              A soma precisa ser exatamente 100 para salvar.
            </span>
          )}
          <Button type="submit" variant="primary" size="sm" disabled={!ok} loading={save.isPending} className="ml-auto">
            Salvar pesos
          </Button>
        </div>
      </form>
    </Section>
  );
}

const refSchema = z.object({
  segment: z.string().trim().min(2, "Informe o segmento."),
  ticket_potential: z.enum(["muito_alto", "alto", "medio", "baixo"]),
  min_ticket: z.coerce.number().min(0, "Não pode ser negativo.").optional(),
  max_ticket: z.coerce.number().min(0).optional(),
  notes: z.string().trim().max(500).optional(),
});
type RefValues = z.infer<typeof refSchema>;

function SegmentReferences() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["segment-references"], queryFn: () => api<SegmentReference[]>("/segment-references") });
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
      ) : (q.data ?? []).length === 0 ? (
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
                <TH>Observações</TH>
                <TH><span className="sr-only">Ações</span></TH>
              </tr>
            </THead>
            <tbody>
              {q.data!.map((r) => (
                <TR key={r.id}>
                  <TD className="font-medium">{r.segment}</TD>
                  <TD>{ticketLabel[r.ticket_potential]}</TD>
                  <TD className="text-right tabular-nums">{formatBRL(r.min_ticket)}</TD>
                  <TD className="text-right tabular-nums">{formatBRL(r.max_ticket)}</TD>
                  <TD className="max-w-[260px] truncate text-gray-700">{r.notes ?? "—"}</TD>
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
      ? { segment: current.segment, ticket_potential: current.ticket_potential as RefValues["ticket_potential"], min_ticket: current.min_ticket ?? undefined, max_ticket: current.max_ticket ?? undefined, notes: current.notes ?? "" }
      : { segment: "", ticket_potential: "medio", min_ticket: undefined, max_ticket: undefined, notes: "" },
  });
  const save = useMutation({
    mutationFn: (v: RefValues) =>
      current ? api(`/segment-references/${current.id}`, { method: "PATCH", body: v }) : api("/segment-references", { method: "POST", body: v }),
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
        <Field label="Segmento" required error={err.segment?.message} className="sm:col-span-2">
          {(id) => <Input id={id} {...form.register("segment")} />}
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
        <div />
        <Field label="Ticket mínimo (R$)" error={err.min_ticket?.message}>
          {(id) => <Input id={id} type="number" min={0} className={cn("tabular-nums")} {...form.register("min_ticket")} />}
        </Field>
        <Field label="Ticket máximo (R$)" error={err.max_ticket?.message}>
          {(id) => <Input id={id} type="number" min={0} className="tabular-nums" {...form.register("max_ticket")} />}
        </Field>
        <Field label="Observações" className="sm:col-span-2">
          {(id) => <Textarea id={id} rows={2} {...form.register("notes")} />}
        </Field>
      </form>
    </Dialog>
  );
}
