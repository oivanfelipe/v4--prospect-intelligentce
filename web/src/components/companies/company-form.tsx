"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import type { CompanyDetail, DuplicateConflict } from "@/lib/types";
import { originLabel, ticketLabel } from "@/lib/labels";
import { UFS } from "@/lib/company-filters";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Dialog } from "@/components/ui/overlay";
import { Section } from "@/components/ui/page-header";
import { useDiscovery } from "./discovery-panel";
import type { QuickInput } from "@/lib/company-input";

const ORIGINS = Object.keys(originLabel) as (keyof typeof originLabel)[];
const REVENUE_RANGES = ["Até R$ 300 mil/mês", "R$ 300 mil a R$ 1 mi/mês", "R$ 1 mi a R$ 5 mi/mês", "Acima de R$ 5 mi/mês", "Não sei"];
const cnpjRe = /^(\d{2}\.?\d{3}\.?\d{3}\/?\d{4}-?\d{2}|\d{14})?$/;

const schema = z.object({
  name: z.string().trim().min(2, "Informe o nome fantasia ou razão social."),
  legal_name: z.string().trim().optional(),
  cnpj: z.string().trim().regex(cnpjRe, "CNPJ deve ter 14 dígitos.").optional(),
  website: z
    .string()
    .trim()
    .refine((v) => v === "" || /^(https?:\/\/)?[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(v), "Informe um site válido, ex.: empresa.com.br")
    .optional(),
  phone: z.string().trim().optional(),
  city: z.string().trim().optional(),
  state: z.string().optional(),
  segment: z.string().trim().optional(),
  origin: z.string().optional(),
  origin_detail: z.string().trim().optional(),
  contact_name: z.string().trim().optional(),
  contact_role: z.string().trim().optional(),
  notes: z.string().trim().max(2000, "Até 2000 caracteres.").optional(),
  revenue_known: z.string().trim().optional(),
  revenue_range: z.string().optional(),
  average_ticket: z
    .string()
    .trim()
    .refine((v) => v === "" || /^\d+([.,]\d{1,2})?$/.test(v), "Informe só o valor em reais, ex.: 1500 ou 1.500,00")
    .optional(),
  referral_context: z.string().trim().max(1000, "Até 1000 caracteres.").optional(),
  start_enrichment: z.boolean(),
});
export type CompanyFormValues = z.infer<typeof schema>;

export function CompanyForm({ initial }: { initial: Partial<QuickInput> & { name?: string } }) {
  const router = useRouter();
  const { start } = useDiscovery();
  const [duplicate, setDuplicate] = useState<DuplicateConflict["duplicate_of"] | null>(null);
  const [pending, setPending] = useState<CompanyFormValues | null>(null);

  const form = useForm<CompanyFormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      name: initial.name ?? "",
      cnpj: initial.cnpj ?? "",
      website: initial.website ?? "",
      legal_name: "",
      phone: "",
      city: "",
      state: "",
      segment: "",
      origin: "indicacao",
      origin_detail: "",
      contact_name: "",
      contact_role: "",
      notes: "",
      revenue_known: "",
      revenue_range: "",
      average_ticket: "",
      referral_context: "",
      start_enrichment: true,
    },
  });
  const { register, handleSubmit, formState, watch } = form;
  const { errors } = formState;
  const origin = watch("origin");

  const create = useMutation({
    mutationFn: (v: CompanyFormValues & { force?: boolean }) => {
      const body = Object.fromEntries(Object.entries(v).filter(([, val]) => val !== "" && val !== undefined)) as Record<string, unknown>;
      const cleanCnpj = typeof body.cnpj === "string" ? body.cnpj.replace(/\D/g, "") : undefined;
      return api<CompanyDetail>("/companies", {
        method: "POST",
        body: { ...body, cnpj: cleanCnpj || undefined, average_ticket: normalizeTicket(v.average_ticket), force: v.force || undefined },
      });
    },
    onSuccess: (company, v) => {
      if (v.start_enrichment) start(company.id, company.name);
      router.push(`/empresas/${company.id}`);
    },
    // Erros comuns (validação, servidor) viram toast em api.ts; 409 de duplicidade abre o diálogo.
    onError: (err, v) => {
      if (err instanceof ApiError && err.duplicateOf) {
        setPending(v);
        setDuplicate(err.duplicateOf as DuplicateConflict["duplicate_of"]);
        return;
      }
    },
  });

  return (
    <>
      <form noValidate onSubmit={handleSubmit((v) => create.mutate(v))} className="space-y-7">
        <Section title="Identificação">
          <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
            <Field label="Nome fantasia" required error={errors.name?.message}>
              {(id) => <Input id={id} autoFocus {...register("name")} aria-invalid={!!errors.name} />}
            </Field>
            <Field label="Razão social" error={errors.legal_name?.message}>
              {(id) => <Input id={id} {...register("legal_name")} />}
            </Field>
            <Field label="CNPJ" hint="Opcional. Com CNPJ, a identificação é mais precisa." error={errors.cnpj?.message}>
              {(id) => <Input id={id} inputMode="numeric" placeholder="00.000.000/0000-00" {...register("cnpj")} aria-invalid={!!errors.cnpj} className="font-mono tabular-nums" />}
            </Field>
            <Field label="Site" error={errors.website?.message}>
              {(id) => <Input id={id} placeholder="empresa.com.br" {...register("website")} aria-invalid={!!errors.website} />}
            </Field>
            <Field label="Telefone">
              {(id) => <Input id={id} inputMode="tel" {...register("phone")} />}
            </Field>
            <Field label="Segmento">
              {(id) => <Input id={id} placeholder="Ex.: Clínicas odontológicas" {...register("segment")} />}
            </Field>
            <Field label="Cidade">
              {(id) => <Input id={id} {...register("city")} />}
            </Field>
            <Field label="UF">
              {(id) => <Select id={id} placeholder="Selecione" {...register("state")} options={UFS.map((u) => ({ value: u, label: u }))} />}
            </Field>
          </div>
        </Section>

        <Section title="Origem e contato" description="De onde veio esta indicação e quem é o contato profissional.">
          <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
            <Field label="Origem">
              {(id) => <Select id={id} {...register("origin")} options={ORIGINS.map((o) => ({ value: o, label: originLabel[o] }))} />}
            </Field>
            <Field label={origin === "indicacao" || origin === "relacionamento" ? "Quem indicou" : "Detalhe da origem"}>
              {(id) => <Input id={id} {...register("origin_detail")} />}
            </Field>
            <div className="hidden xl:block" />
            <Field label="Contato profissional">
              {(id) => <Input id={id} {...register("contact_name")} />}
            </Field>
            <Field label="Cargo">
              {(id) => <Input id={id} {...register("contact_role")} />}
            </Field>
          </div>
        </Section>

        <Section title="Financeiro e contexto" description="Use o que você já sabe. Não estimamos o que não foi informado.">
          <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2 xl:grid-cols-3">
            <Field label="Faturamento conhecido" hint="Valor ou comentário, ex.: “informado pelo sócio, ~R$ 400 mil/mês”.">
              {(id) => <Input id={id} {...register("revenue_known")} />}
            </Field>
            <Field label="Faixa de faturamento">
              {(id) => <Select id={id} placeholder="Não informado" {...register("revenue_range")} options={REVENUE_RANGES.map((r) => ({ value: r, label: r }))} />}
            </Field>
            <Field label="Ticket médio (R$)" hint={`Referência de venda do cliente. Potencial atual: ${ticketLabel.medio.toLowerCase()} ou indeterminado.`} error={errors.average_ticket?.message}>
              {(id) => <Input id={id} inputMode="decimal" placeholder="1.500,00" {...register("average_ticket")} aria-invalid={!!errors.average_ticket} />}
            </Field>
            <Field label="Contexto da indicação" className="sm:col-span-2 xl:col-span-3" error={errors.referral_context?.message}>
              {(id) => <Textarea id={id} rows={2} {...register("referral_context")} />}
            </Field>
            <Field label="Observações" className="sm:col-span-2 xl:col-span-3" error={errors.notes?.message}>
              {(id) => <Textarea id={id} rows={3} {...register("notes")} />}
            </Field>
          </div>
        </Section>

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-gray-200 pt-4">
          <label className="flex items-center gap-2 text-[13px] text-gray-900">
            <Checkbox {...register("start_enrichment")} />
            Iniciar enriquecimento agora (CNPJ, site, sinais públicos)
          </label>
          <div className="flex gap-2">
            <Link href="/empresas" className="inline-flex h-8 items-center rounded-md border border-gray-300 bg-white px-3 text-[13px] font-medium text-gray-900 hover:bg-gray-50">
              Cancelar
            </Link>
            <Button type="submit" variant="primary" loading={create.isPending}>
              Cadastrar empresa
            </Button>
          </div>
        </div>
      </form>

      <Dialog
        open={!!duplicate}
        onClose={() => setDuplicate(null)}
        title="Esta empresa já está na base"
        description={
          duplicate ? (
            <>
              Encontramos <span className="font-medium">{duplicate.name}</span> pelo CNPJ ou domínio. Abra a existente para não duplicar.
            </>
          ) : null
        }
        footer={
          <>
            <Button variant="secondary" onClick={() => {
              setDuplicate(null);
              if (pending) create.mutate({ ...pending, force: true });
            }}>
              Cadastrar mesmo assim
            </Button>
            <Button variant="primary" onClick={() => duplicate && router.push(`/empresas/${duplicate.id}`)}>
              Abrir empresa existente
            </Button>
          </>
        }
      />
    </>
  );
}

/** "1.500,00" → "1500.00" (formato aceito pelo backend). */
function normalizeTicket(v?: string): string | undefined {
  if (!v) return undefined;
  return v.replace(/\./g, "").replace(",", ".");
}
