"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History, RefreshCw, Search, Upload } from "lucide-react";
import { api } from "@/lib/api";
import type { InstructionVersion, KnowledgeDocument, KnowledgeDocumentDetail, KnowledgeHit } from "@/lib/types";
import { classificationLabel } from "@/lib/labels";
import { formatDate, formatDateTime } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, Sheet } from "@/components/ui/overlay";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { Tabs } from "@/components/ui/tabs";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

const CATEGORIES = ["metodologia", "produto", "comercial", "cases", "argumentos", "juridico", "outros"];
const CLASSES = Object.keys(classificationLabel) as (keyof typeof classificationLabel)[];

const docSchema = z.object({
  title: z.string().trim().min(3, "Informe um título."),
  category: z.string().min(1),
  classification: z.enum(CLASSES as [string, ...string[]]),
  content: z.string().optional(),
});
type DocValues = z.infer<typeof docSchema>;

export function KnowledgeAdmin() {
  const [tab, setTab] = useState<"docs" | "instructions" | "search">("docs");
  return (
    <div className="space-y-7 p-6">
      <Tabs
        label="Seções de conhecimento"
        value={tab}
        onChange={setTab}
        items={[
          { value: "docs", label: "Documentos" },
          { value: "instructions", label: "Instruções globais" },
          { value: "search", label: "Busca de teste" },
        ]}
      />
      {tab === "docs" && <DocumentsSection />}
      {tab === "instructions" && <InstructionsSection />}
      {tab === "search" && <SearchSection />}
    </div>
  );
}

function DocumentsSection() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["knowledge", "docs"], queryFn: () => api<KnowledgeDocument[]>("/knowledge/documents") });
  const [editing, setEditing] = useState<KnowledgeDocument | "new" | null>(null);
  const [history, setHistory] = useState<KnowledgeDocument | null>(null);
  const historyDetail = useQuery({
    queryKey: ["knowledge", "doc", history?.id],
    queryFn: () => api<KnowledgeDocumentDetail>(`/knowledge/documents/${history!.id}`),
    enabled: !!history,
  });
  const [removing, setRemoving] = useState<KnowledgeDocument | null>(null);

  const toggle = useMutation({
    mutationFn: (d: KnowledgeDocument) => api(`/knowledge/documents/${d.id}`, { method: "PATCH", body: { active: !d.active } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["knowledge"] }),
  });
  const reindex = useMutation({
    mutationFn: (d: KnowledgeDocument) => api(`/knowledge/documents/${d.id}/reindex`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["knowledge"] }),
  });
  const del = useMutation({
    mutationFn: (d: KnowledgeDocument) => api(`/knowledge/documents/${d.id}`, { method: "DELETE" }),
    onSuccess: () => {
      setRemoving(null);
      qc.invalidateQueries({ queryKey: ["knowledge"] });
    },
  });

  return (
    <Section
      title="Documentos de apoio"
      description="Material que a IA pode consultar. Só documentos com classificação adequada entram na análise e nunca saem pela API externa."
      actions={
        <Button variant="primary" size="sm" onClick={() => setEditing("new")}>
          <Upload className="size-3.5" aria-hidden="true" /> Novo documento
        </Button>
      }
    >
      {q.isPending ? (
        <BlockSkeleton lines={5} />
      ) : (q.data ?? []).length === 0 ? (
        <EmptyState title="Nenhum documento ainda" description="Envie metodologia, argumentos e materiais comerciais em PDF, DOCX, Markdown ou texto." />
      ) : (
        <TableWrap className="rounded-md border border-gray-200">
          <DataTable aria-label="Documentos de conhecimento">
            <THead>
              <tr>
                <TH>Título</TH>
                <TH>Categoria</TH>
                <TH>Classificação</TH>
                <TH className="text-right">Versão</TH>
                <TH className="text-right">Trechos</TH>
                <TH>Atualizado</TH>
                <TH>Situação</TH>
                <TH><span className="sr-only">Ações</span></TH>
              </tr>
            </THead>
            <tbody>
              {q.data!.map((d) => (
                <TR key={d.id}>
                  <TD className="font-medium">{d.title}</TD>
                  <TD>{d.category}</TD>
                  <TD>{classificationLabel[d.classification]}</TD>
                  <TD className="text-right tabular-nums">v{d.current_version}</TD>
                  <TD className="text-right tabular-nums">{d.chunks}</TD>
                  <TD className="whitespace-nowrap">{formatDate(d.updated_at)}</TD>
                  <TD>{d.active ? <Badge tone="success">Ativo</Badge> : <Badge tone="neutral">Inativo</Badge>}</TD>
                  <TD className="text-right whitespace-nowrap">
                    <div className="flex justify-end gap-0.5">
                      <Button variant="ghost" size="sm" onClick={() => setEditing(d)}>Editar</Button>
                      <Button variant="ghost" size="sm" onClick={() => setHistory(d)} aria-label={`Versões de ${d.title}`}>
                        <History className="size-3.5" aria-hidden="true" />
                      </Button>
                      <Button variant="ghost" size="sm" loading={reindex.isPending} onClick={() => reindex.mutate(d)} aria-label={`Reindexar ${d.title}`}>
                        <RefreshCw className="size-3.5" aria-hidden="true" />
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => toggle.mutate(d)}>{d.active ? "Desativar" : "Ativar"}</Button>
                      <Button variant="ghost" size="sm" onClick={() => setRemoving(d)}>Excluir</Button>
                    </div>
                  </TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}
      <DocumentDialog target={editing} onClose={() => setEditing(null)} />
      <Sheet open={!!history} onClose={() => setHistory(null)} title={`Versões: ${history?.title ?? ""}`} width={520}>
        {historyDetail.isPending ? (
          <div className="p-5"><BlockSkeleton lines={4} /></div>
        ) : (
          <ul className="divide-y divide-gray-200 p-5">
            {(historyDetail.data?.versions ?? []).map((v) => (
              <li key={v.version} className="py-3 text-[13px]">
                <p className="font-medium">Versão {v.version}{v.version === historyDetail.data?.current_version && " (atual)"}</p>
                <p className="text-[12.5px] text-gray-700">{formatDateTime(v.created_at)}</p>
                {v.original_filename && <p className="text-[12.5px] text-gray-800">Arquivo: {v.original_filename}</p>}
              </li>
            ))}
            {(historyDetail.data?.versions ?? []).length === 0 && <li className="py-3 text-[13px] text-gray-700">Sem histórico de versões.</li>}
          </ul>
        )}
      </Sheet>
      <ConfirmDialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        onConfirm={() => removing && del.mutate(removing)}
        loading={del.isPending}
        danger
        title="Excluir documento?"
        confirmLabel="Excluir"
        description={<>Os trechos de <span className="font-medium">{removing?.title}</span> saem da busca da IA. As versões antigas ficam na auditoria.</>}
      />
    </Section>
  );
}

function DocumentDialog({ target, onClose }: { target: KnowledgeDocument | "new" | null; onClose: () => void }) {
  const qc = useQueryClient();
  const current = target && target !== "new" ? target : null;
  const [file, setFile] = useState<File | null>(null);
  const form = useForm<DocValues>({
    resolver: zodResolver(docSchema),
    values: {
      title: current?.title ?? "",
      category: current?.category ?? "metodologia",
      classification: current?.classification ?? "interno",
      content: "",
    },
  });
  const save = useMutation({
    mutationFn: async (v: DocValues) => {
      if (current) return api(`/knowledge/documents/${current.id}`, { method: "PATCH", body: { title: v.title, category: v.category, classification: v.classification } });
      if (file) {
        const fd = new FormData();
        fd.append("file", file);
        fd.append("title", v.title);
        fd.append("category", v.category);
        fd.append("classification", v.classification);
        return api("/knowledge/documents", { method: "POST", form: fd });
      }
      return api("/knowledge/documents", { method: "POST", body: v });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["knowledge"] });
      setFile(null);
      onClose();
    },
  });
  const err = form.formState.errors;
  return (
    <Dialog
      open={!!target}
      onClose={onClose}
      title={current ? "Editar metadados" : "Novo documento"}
      description={current ? "Aqui é possível editar título, categoria e classificação." : "Envie um arquivo ou cole o texto. O conteúdo vira a versão 1."}
      width={600}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>Cancelar</Button>
          <Button variant="primary" loading={save.isPending} onClick={form.handleSubmit((v) => save.mutate(v))}>Salvar</Button>
        </>
      }
    >
      <form className="grid gap-3 sm:grid-cols-2" noValidate>
        <Field label="Título" required error={err.title?.message} className="sm:col-span-2">
          {(id) => <Input id={id} {...form.register("title")} />}
        </Field>
        <Field label="Categoria">
          {(id) => <Select id={id} {...form.register("category")} options={CATEGORIES.map((c) => ({ value: c, label: c.charAt(0).toUpperCase() + c.slice(1) }))} />}
        </Field>
        <Field label="Classificação" hint="Interno e confidencial nunca saem pela API externa.">
          {(id) => <Select id={id} {...form.register("classification")} options={CLASSES.map((c) => ({ value: c, label: classificationLabel[c] }))} />}
        </Field>
        {!current && (
          <>
            <Field label="Arquivo (opcional)" hint="PDF, DOCX, MD ou TXT. Sem arquivo, use o texto abaixo." className="sm:col-span-2">
              {(id) => <input id={id} type="file" accept=".pdf,.docx,.md,.txt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} className="text-[13px] file:mr-3 file:h-8 file:rounded-md file:border file:border-gray-300 file:bg-white file:px-3 file:text-[13px]" />}
            </Field>
            <Field label="Conteúdo (texto)" className="sm:col-span-2">
              {(id) => <Textarea id={id} rows={5} disabled={!!file} {...form.register("content")} />}
            </Field>
          </>
        )}
      </form>
    </Dialog>
  );
}

function InstructionsSection() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["knowledge", "instructions"], queryFn: () => api<InstructionVersion | null>("/knowledge/instructions") });
  const versions = useQuery({ queryKey: ["knowledge", "instructions", "versions"], queryFn: () => api<InstructionVersion[]>("/knowledge/instructions/versions") });
  const [draft, setDraft] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (content: string) => api("/knowledge/instructions", { method: "PUT", body: { content } }),
    onSuccess: () => {
      setDraft(null);
      qc.invalidateQueries({ queryKey: ["knowledge", "instructions"] });
    },
  });

  if (q.isPending) return <BlockSkeleton lines={8} />;
  const current: InstructionVersion = q.data ?? { id: 0, version: 0, content: "", notes: null };
  const value = draft ?? current.content;

  return (
    <div className="grid gap-7 xl:grid-cols-[minmax(0,1fr)_320px]">
      <Section
        title={`Instruções globais · versão ${current.version} ativa`}
        description="Valem para todos os relatórios. Descreva tom, limites e o que nunca afirmar. Salvar cria uma nova versão ativa."
      >
        <div className="space-y-3">
          <Textarea aria-label="Texto das instruções globais" rows={16} value={value} onChange={(e) => setDraft(e.target.value)} className="font-mono text-[12.5px] leading-5" />
          <div className="flex items-center gap-2">
            <Button variant="primary" size="sm" disabled={draft === null || draft === current.content} loading={save.isPending} onClick={() => draft !== null && save.mutate(draft)}>
              Salvar nova versão
            </Button>
            {draft !== null && (
              <Button variant="ghost" size="sm" onClick={() => setDraft(null)}>
                Descartar alterações
              </Button>
            )}
          </div>
        </div>
      </Section>
      <Section title="Histórico de versões">
        {versions.isPending ? (
          <BlockSkeleton lines={4} />
        ) : (
          <ol className="divide-y divide-gray-200 border-y border-gray-200">
            {(versions.data ?? []).map((v) => (
              <li key={v.version} className="flex items-center justify-between gap-2 py-2.5 text-[13px]">
                <div>
                  <p className="font-medium">Versão {v.version}</p>
                  <p className="text-[12px] text-gray-700">{formatDateTime(v.created_at)}{v.notes ? ` · ${v.notes}` : ""}</p>
                </div>
                {v.active ? <Badge tone="black">Ativa</Badge> : <Button variant="ghost" size="sm" onClick={() => setDraft(v.content)}>Carregar</Button>}
              </li>
            ))}
          </ol>
        )}
      </Section>
    </div>
  );
}

function SearchSection() {
  const [q, setQ] = useState("");
  const [submitted, setSubmitted] = useState("");
  const hits = useQuery({
    queryKey: ["knowledge", "search", submitted],
    queryFn: () => api<KnowledgeHit[]>("/knowledge/search", { query: { q: submitted } }),
    enabled: submitted.length >= 3,
  });
  return (
    <Section title="Busca de teste" description="Veja quais trechos a IA recuperaria para uma pergunta. Use para validar documentos novos.">
      <form
        className="mb-4 flex max-w-2xl gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setSubmitted(q.trim());
        }}
      >
        <Input aria-label="Pergunta de teste" placeholder="Ex.: quais argumentos para clínicas com baixa recorrência?" value={q} onChange={(e) => setQ(e.target.value)} className="h-9" />
        <Button type="submit" variant="primary" disabled={q.trim().length < 3}>
          <Search className="size-3.5" aria-hidden="true" /> Buscar
        </Button>
      </form>
      {!submitted ? (
        <p className="text-[13px] text-gray-700">Digite pelo menos 3 caracteres.</p>
      ) : hits.isPending ? (
        <BlockSkeleton lines={4} />
      ) : (hits.data ?? []).length === 0 ? (
        <EmptyState title="Nenhum trecho recuperado" description="Tente outros termos ou verifique se o documento está ativo e indexado." />
      ) : (
        <ol className="space-y-3">
          {hits.data!.map((h) => (
            <li key={h.chunk_id} className="rounded-md border border-gray-200 p-3">
              <p className="text-[12.5px] text-gray-700">
                <span className="font-medium text-gray-900">{h.title}</span>
                {h.heading && <> · {h.heading}</>} · relevância {h.rank.toFixed(2)}
              </p>
              <p className="mt-1.5 text-[13px] leading-5 text-gray-900">{h.text}</p>
            </li>
          ))}
        </ol>
      )}
    </Section>
  );
}
