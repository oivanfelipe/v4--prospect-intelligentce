"use client";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import type { CompanyDetail, ManualInformation } from "@/lib/types";
import { classificationLabel, confidenceLabel, manualCategoryLabel, manualKindLabel } from "@/lib/labels";
import { formatDate } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/overlay";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";


const CATEGORIES = Object.keys(manualCategoryLabel);
const KINDS = Object.keys(manualKindLabel) as [string, ...string[]];
const CLASSIFICATIONS = Object.keys(classificationLabel) as [string, ...string[]];
const CONFIDENCES = ["alta", "media", "baixa"] as const;

const schema = z
  .object({
    category: z.string().min(1, "Escolha uma categoria."),
    content: z.string().trim().min(5, "Descreva a informação com pelo menos 5 caracteres."),
    kind: z.enum(KINDS, { errorMap: () => ({ message: "Escolha o tipo." }) }),
    source: z.string().trim().max(255).optional(),
    info_date: z.string().optional(),
    confidence: z.enum(CONFIDENCES),
    evidence_url: z.union([z.literal(""), z.string().url("Informe um link válido (https://…).")]).optional(),
    classification: z.enum(CLASSIFICATIONS),
    external_use_allowed: z.boolean(),
    ai_use_allowed: z.boolean(),
  })
  .refine((v) => !(v.external_use_allowed && (v.classification === "interno" || v.classification === "confidencial")), {
    path: ["external_use_allowed"],
    message: "Informação interna ou confidencial não pode sair pela API externa. Reclassifique antes.",
  });
type Values = z.infer<typeof schema>;

const EMPTY: Values = {
  category: "contexto",
  content: "",
  kind: "relato",
  source: "",
  info_date: "",
  confidence: "media",
  evidence_url: "",
  classification: "interno",
  external_use_allowed: false,
  ai_use_allowed: true,
};

export function ManualInfoDialog({
  open,
  onClose,
  companyId,
  item,
}: {
  open: boolean;
  onClose: () => void;
  companyId: string;
  item: ManualInformation | null;
}) {
  const qc = useQueryClient();
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const { register, handleSubmit, formState, reset, watch } = form;
  const { errors } = formState;
  const classification = watch("classification");

  useEffect(() => {
    if (!open) return;
    reset(
      item
        ? {
            category: item.category,
            content: item.content,
            kind: item.kind,
            source: item.source ?? "",
            info_date: item.info_date ?? "",
            confidence: item.confidence,
            evidence_url: item.evidence_url ?? "",
            classification: item.classification,
            external_use_allowed: item.external_use_allowed,
            ai_use_allowed: item.ai_use_allowed,
          }
        : EMPTY,
    );
  }, [open, item, reset]);

  const save = useMutation({
    mutationFn: (v: Values) => {
      const body = { ...v, source: v.source || null, info_date: v.info_date || null, evidence_url: v.evidence_url || null };
      return item
        ? api(`/companies/${companyId}/manual-info/${item.id}`, { method: "PATCH", body })
        : api(`/companies/${companyId}/manual-info`, { method: "POST", body });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["company", companyId] });
      onClose();
    },
  });

  return (
    <Dialog
      open={open}
      onClose={onClose}
      width={640}
      title={item ? "Editar informação manual" : "Adicionar informação manual"}
      description="Informação manual verificada tem prioridade sobre a coleta automática. Sempre registre a fonte."
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button variant="primary" loading={save.isPending} onClick={handleSubmit((v) => save.mutate(v))}>
            {item ? "Salvar alterações" : "Adicionar informação"}
          </Button>
        </>
      }
    >
      <form className="grid grid-cols-1 gap-x-4 gap-y-3 sm:grid-cols-2" noValidate onSubmit={(e) => e.preventDefault()}>
        <Field label="Categoria" required error={errors.category?.message}>
          {(id) => <Select id={id} {...register("category")} options={CATEGORIES.map((k) => ({ value: k, label: manualCategoryLabel[k] }))} />}
        </Field>
        <Field label="Tipo" required hint="Confirmada, estimativa, relato ou hipótese." error={errors.kind?.message}>
          {(id) => <Select id={id} {...register("kind")} options={KINDS.map((k) => ({ value: k, label: manualKindLabel[k as keyof typeof manualKindLabel] }))} />}
        </Field>
        <Field label="Conteúdo" required className="sm:col-span-2" error={errors.content?.message}>
          {(id) => <Textarea id={id} rows={3} {...register("content")} aria-invalid={!!errors.content} />}
        </Field>
        <Field label="Fonte" hint="Quem informou, documento ou canal." error={errors.source?.message}>
          {(id) => <Input id={id} {...register("source")} />}
        </Field>
        <Field label="Data da informação" error={errors.info_date?.message}>
          {(id) => <Input id={id} type="date" {...register("info_date")} />}
        </Field>
        <Field label="Confiança" error={errors.confidence?.message}>
          {(id) => <Select id={id} {...register("confidence")} options={CONFIDENCES.map((c) => ({ value: c, label: confidenceLabel[c] }))} />}
        </Field>
        <Field label="Link de evidência" error={errors.evidence_url?.message}>
          {(id) => <Input id={id} type="url" placeholder="https://" {...register("evidence_url")} aria-invalid={!!errors.evidence_url} />}
        </Field>
        <Field label="Classificação" required error={errors.classification?.message}>
          {(id) => (
            <Select id={id} {...register("classification")} options={CLASSIFICATIONS.map((c) => ({ value: c, label: classificationLabel[c as keyof typeof classificationLabel] }))} />
          )}
        </Field>
        <div className="space-y-2 sm:col-span-2">
          <label className="flex items-center gap-2 text-[13px]">
            <Checkbox {...register("external_use_allowed")} />
            Uso externo autorizado (pode sair pela API externa)
          </label>
          {errors.external_use_allowed && (
            <p role="alert" className="text-[12px] text-danger-ink">
              {errors.external_use_allowed.message}
            </p>
          )}
          <label className="flex items-center gap-2 text-[13px]">
            <Checkbox {...register("ai_use_allowed")} />
            Uso pela IA autorizado (pode entrar no contexto de análise)
          </label>
          <p className="text-[12px] text-muted">
            Classificação atual: {classificationLabel[classification as keyof typeof classificationLabel]}. Confidencial e interno nunca saem pela API externa.
          </p>
        </div>
      </form>
    </Dialog>
  );
}

export function ManualInfoTab({ c }: { c: CompanyDetail }) {
  const [editing, setEditing] = useState<ManualInformation | null>(null);
  const [open, setOpen] = useState(false);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[13px] text-gray-700">
          Dados que a equipe obteve fora do sistema. Quanto mais fonte e data, mais a informação pesa na elegibilidade.
        </p>
        <Button
          variant="primary"
          size="sm"
          onClick={() => {
            setEditing(null);
            setOpen(true);
          }}
        >
          <Plus className="size-3.5" aria-hidden="true" />
          Adicionar informação
        </Button>
      </div>

      {c.manual_info.length === 0 ? (
        <EmptyState title="Nenhuma informação manual" description="Faturamento, equipe, dores e contexto que você souber aparecem aqui com fonte e confiança." />
      ) : (
        <ul className="divide-y divide-gray-200 border-y border-gray-200">
          {c.manual_info.map((m) => (
            <li key={m.id} className="grid gap-2 py-3 md:grid-cols-[minmax(0,1fr)_auto]">
              <div className="min-w-0 space-y-1.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <Badge tone="outline">{manualCategoryLabel[m.category] ?? m.category}</Badge>
                  <Badge tone={m.kind === "confirmada" ? "success" : m.kind === "hipotese" ? "neutral" : "info"}>{manualKindLabel[m.kind]}</Badge>
                  {m.is_verified && (
                    <Badge tone="black">
                      <ShieldCheck className="size-3" aria-hidden="true" /> Verificada
                    </Badge>
                  )}
                  <span className="text-[12px] text-muted">{classificationLabel[m.classification]}</span>
                </div>
                <p className="text-[13.5px] text-gray-900">{m.content}</p>
                <p className="text-[12px] text-muted">
                  Fonte: {m.source ?? "não informada"} · data: {formatDate(m.info_date)} · confiança {confidenceLabel[m.confidence].toLowerCase()}
                  {m.evidence_url && (
                    <>
                      {" · "}
                      <a href={m.evidence_url} target="_blank" rel="noopener noreferrer" className="underline-offset-2 hover:underline">
                        evidência
                        <span className="sr-only"> (abre em nova aba)</span>
                      </a>
                    </>
                  )}
                </p>
              </div>
              <div className="flex flex-col items-start gap-2 md:items-end">
                <div className="flex gap-1.5 text-[12px]">
                  <Badge tone={m.external_use_allowed ? "info" : "neutral"}>API externa: {m.external_use_allowed ? "sim" : "não"}</Badge>
                  <Badge tone={m.ai_use_allowed ? "info" : "neutral"}>IA: {m.ai_use_allowed ? "sim" : "não"}</Badge>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setEditing(m);
                    setOpen(true);
                  }}
                >
                  <Pencil className="size-3.5" aria-hidden="true" />
                  Editar
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      <ManualInfoDialog open={open} onClose={() => setOpen(false)} companyId={c.id} item={editing} />
    </div>
  );
}

