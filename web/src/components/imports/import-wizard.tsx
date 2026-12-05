"use client";
import { useCallback, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, FileSpreadsheet, Upload } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { ImportBatch, ImportConfirmResult, ImportUploadResult } from "@/lib/types";
import { formatDateTime, formatInt } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, Input } from "@/components/ui/input";
import { Field } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

/** Rótulos dos campos do sistema (IMPORT_FIELDS do backend). */
const importFieldLabel: Record<string, string> = {
  name: "Nome",
  legal_name: "Razão social",
  cnpj: "CNPJ",
  phone: "Telefone",
  website: "Site",
  city: "Cidade",
  state: "UF",
  segment: "Segmento",
  revenue: "Faturamento",
  employees: "Funcionários",
  email: "E-mail",
  address: "Endereço",
  contact_name: "Contato",
  notes: "Observações",
  ignore: "Ignorar",
};

const batchStatusLabel: Record<string, string> = {
  uploaded: "Aguardando confirmação",
  imported: "Concluído",
};

type Step = "upload" | "mapping" | "confirm" | "result";
const STEPS: { id: Step; label: string }[] = [
  { id: "upload", label: "Arquivo" },
  { id: "mapping", label: "Mapeamento" },
  { id: "confirm", label: "Confirmação" },
  { id: "result", label: "Resultado" },
];
const ACCEPT = [".csv", ".xlsx", ".xls"];

function Stepper({ current }: { current: Step }) {
  const idx = STEPS.findIndex((s) => s.id === current);
  return (
    <ol className="flex flex-wrap gap-2 text-[13px]" aria-label="Etapas da importação">
      {STEPS.map((s, i) => (
        <li
          key={s.id}
          aria-current={s.id === current ? "step" : undefined}
          className={cn(
            "flex items-center gap-2 rounded-md border px-2.5 py-1.5",
            i === idx ? "border-gray-900 bg-gray-900 text-white" : i < idx ? "border-gray-300 text-gray-900" : "border-gray-200 text-gray-600",
          )}
        >
          <span className="font-mono tabular-nums">{i + 1}</span>
          {s.label}
        </li>
      ))}
    </ol>
  );
}

export function ImportWizard() {
  const [step, setStep] = useState<Step>("upload");
  const [file, setFile] = useState<File | null>(null);
  const [origin, setOrigin] = useState("");
  const [upload, setUpload] = useState<ImportUploadResult | null>(null);
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const [enrich, setEnrich] = useState(true);
  const [result, setResult] = useState<ImportConfirmResult | null>(null);
  const [dragging, setDragging] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const qc = useQueryClient();

  const pick = (f: File | undefined) => {
    if (!f) return;
    const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
    if (!ACCEPT.includes(ext)) {
      setFileError("Formato não aceito. Envie CSV, XLSX ou XLS.");
      return;
    }
    setFileError(null);
    setFile(f);
  };

  const onDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    pick(e.dataTransfer.files[0]);
  }, []);

  const send = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      fd.append("file", file!);
      if (origin) fd.append("origin_label", origin);
      return api<ImportUploadResult>("/imports/upload", { method: "POST", form: fd });
    },
    onSuccess: (res) => {
      setUpload(res);
      setMapping(res.suggested_mapping);
      setStep("mapping");
    },
    onError: (err) => {
      if (err instanceof ApiError && err.status === 413) setFileError("Arquivo muito grande para importar.");
    },
  });

  const confirm = useMutation({
    mutationFn: () => api<ImportConfirmResult>(`/imports/${upload!.batch_id}/confirm`, { method: "POST", body: { mapping, start_enrichment: enrich } }),
    onSuccess: (res) => {
      setResult(res);
      setStep("result");
      qc.invalidateQueries({ queryKey: ["imports"] });
    },
  });

  const mappedFields = useMemo(() => new Set(Object.values(mapping).filter(Boolean)), [mapping]);
  const hasName = mappedFields.has("name");

  const reset = () => {
    setStep("upload");
    setFile(null);
    setUpload(null);
    setResult(null);
    setMapping({});
  };

  return (
    <div className="space-y-7">
      <Stepper current={step} />

      {step === "upload" && (
        <Section title="Envie a planilha" description="Uma linha por empresa. A primeira linha deve ter os nomes das colunas.">
          <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_280px]">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              className={cn(
                "flex min-h-56 flex-col items-center justify-center gap-3 rounded-md border border-dashed px-6 py-10 text-center transition-colors",
                dragging ? "border-v4-red bg-v4-red-tint" : "border-gray-400 bg-gray-50",
              )}
            >
              <FileSpreadsheet className="size-8 text-gray-500" aria-hidden="true" />
              {file ? (
                <p className="text-[14px] font-medium text-gray-900">
                  {file.name} <span className="font-normal text-gray-700">({Math.max(1, Math.round(file.size / 1024))} KB)</span>
                </p>
              ) : (
                <p className="text-[14px] text-gray-900">Arraste o arquivo aqui</p>
              )}
              <p className="text-[12.5px] text-gray-700">CSV, XLSX ou XLS, até 10 MB.</p>
              <input
                ref={inputRef}
                id="arquivo-importacao"
                type="file"
                accept={ACCEPT.join(",")}
                className="sr-only"
                onChange={(e) => pick(e.target.files?.[0])}
              />
              <Button variant="secondary" onClick={() => inputRef.current?.click()}>
                <Upload className="size-3.5" aria-hidden="true" />
                {file ? "Escolher outro arquivo" : "Escolher arquivo"}
              </Button>
              {fileError && (
                <p role="alert" className="text-[13px] text-danger-ink">
                  {fileError}
                </p>
              )}
            </div>
            <div className="space-y-4">
              <Field label="Origem deste lote" hint="Ex.: Indicações do evento X, planilha de networking de março.">
                {(id) => <Input id={id} value={origin} onChange={(e) => setOrigin(e.target.value)} />}
              </Field>
              <Button variant="primary" className="w-full" disabled={!file} loading={send.isPending} onClick={() => send.mutate()}>
                Ler colunas e continuar
              </Button>
              <p className="text-[12.5px] text-gray-700">Duplicidades não são mescladas sozinhas. Elas aparecem em Duplicidades para revisão.</p>
            </div>
          </div>
        </Section>
      )}

      {step === "mapping" && upload && (
        <Section
          title="Mapeie as colunas"
          description={`${upload.headers.length} colunas encontradas. Confira a sugestão; ajuste se algo estiver errado. Nome é obrigatório.`}
          actions={
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => setStep("upload")}>
                Voltar
              </Button>
              <Button variant="primary" disabled={!hasName} onClick={() => setStep("confirm")}>
                Continuar
              </Button>
            </div>
          }
        >
          {!hasName && (
            <p role="alert" className="mb-3 text-[13px] text-danger-ink">
              Nenhuma coluna foi associada ao campo Nome. Escolha a coluna com o nome das empresas.
            </p>
          )}
          <TableWrap maxHeight="360px" className="rounded-md border border-gray-200">
            <DataTable aria-label="Mapeamento de colunas">
              <THead>
                <tr>
                  <TH>Coluna da planilha</TH>
                  <TH>Campo no sistema</TH>
                  <TH>Exemplos (primeiras linhas)</TH>
                </tr>
              </THead>
              <tbody>
                {upload.headers.map((h) => (
                  <TR key={h} className="h-auto">
                    <TD className="py-2 font-medium">{h}</TD>
                    <TD className="py-2">
                      <Select
                        aria-label={`Campo para a coluna ${h}`}
                        value={mapping[h] ?? ""}
                        placeholder="Ignorar coluna"
                        onChange={(e) => setMapping((m) => ({ ...m, [h]: e.target.value || null }))}
                        options={upload.fields.map((f) => ({ value: f, label: importFieldLabel[f] ?? f }))}
                        className="w-56"
                      />
                    </TD>
                    <TD className="py-2 text-gray-700">
                      <span className="line-clamp-1 max-w-[320px]">
                        {upload.preview_rows
                          .slice(0, 3)
                          .map((r) => r[h])
                          .filter((v) => v != null && v !== "")
                          .join(" · ") || "—"}
                      </span>
                    </TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>

          <h4 className="mt-6 mb-2 text-[13px] font-semibold text-gray-900">Prévia das {upload.preview_rows.length} primeiras linhas</h4>
          <TableWrap maxHeight="320px" className="rounded-md border border-gray-200">
            <DataTable aria-label="Prévia da importação">
              <THead>
                <tr>
                  <TH className="w-10">#</TH>
                  {upload.headers.map((h) => (
                    <TH key={h} className={cn(mapping[h] ? "text-gray-900" : "text-gray-500")}>
                      {mapping[h] ? (importFieldLabel[mapping[h]!] ?? mapping[h]) : "Ignorada"}
                    </TH>
                  ))}
                </tr>
              </THead>
              <tbody>
                {upload.preview_rows.map((r, i) => (
                  <TR key={i}>
                    <TD className="text-muted tabular-nums">{i + 1}</TD>
                    {upload.headers.map((h) => (
                      <TD key={h} className={cn("max-w-[200px] truncate", !mapping[h] && "text-gray-500")}>
                        {r[h] == null || r[h] === "" ? "—" : String(r[h])}
                      </TD>
                    ))}
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        </Section>
      )}

      {step === "confirm" && upload && (
        <Section title="Confirme a importação">
          <div className="max-w-2xl space-y-4">
            <p className="text-[14px] text-gray-900">
              Lote de <span className="font-medium">{file?.name}</span>
              {origin && <> · origem: {origin}</>}. Empresas já existentes serão vinculadas ou sinalizadas em Duplicidades.
            </p>
            <label className="flex items-start gap-2 rounded-md border border-gray-200 p-3 text-[13px]">
              <Checkbox checked={enrich} onChange={(e) => setEnrich(e.target.checked)} className="mt-0.5" />
              <span>
                <span className="font-medium text-gray-900">Iniciar enriquecimento agora</span>
                <span className="block text-gray-700">Consulta CNPJ, site e sinais públicos em segundo plano. Você pode desmarcar e enriquecer depois, em lote.</span>
              </span>
            </label>
            <div className="flex gap-2">
              <Button variant="secondary" onClick={() => setStep("mapping")}>
                Voltar
              </Button>
              <Button variant="primary" loading={confirm.isPending} onClick={() => confirm.mutate()}>
                Importar {upload.preview_rows.length > 0 ? "o lote" : ""}
              </Button>
            </div>
          </div>
        </Section>
      )}

      {step === "result" && result && (
        <Section title="Importação concluída">
          <div className="space-y-5">
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                { label: "Importadas", value: result.imported, tone: "text-gray-900" },
                { label: "Vinculadas a existentes", value: result.matched_existing, tone: "text-gray-900" },
                { label: "Duplicidades sinalizadas", value: result.duplicates_flagged, tone: "text-warning-ink" },
                { label: "Inválidas", value: result.invalid, tone: result.invalid ? "text-danger-ink" : "text-gray-900" },
              ].map((k) => (
                <div key={k.label} className="rounded-md border border-gray-200 px-4 py-3">
                  <dt className="text-[12px] text-muted">{k.label}</dt>
                  <dd className={cn("mt-1 font-mono text-[24px] leading-7 font-semibold tabular-nums", k.tone)}>{formatInt(k.value)}</dd>
                </div>
              ))}
            </dl>
            <div className="flex flex-wrap gap-2">
              <Link href="/empresas" className="inline-flex h-8 items-center rounded-md bg-v4-red-dark px-3 text-[13px] font-medium text-white hover:bg-v4-red-deeper">
                <CheckCircle2 className="mr-2 size-3.5" aria-hidden="true" /> Ver empresas
              </Link>
              {result.duplicates_flagged > 0 && (
                <Link href="/duplicidades" className="inline-flex h-8 items-center rounded-md border border-gray-300 bg-white px-3 text-[13px] font-medium text-gray-900 hover:bg-gray-50">
                  Revisar duplicidades
                </Link>
              )}
              <Button variant="secondary" onClick={reset}>
                Nova importação
              </Button>
            </div>
          </div>
        </Section>
      )}

      <BatchHistory />
    </div>
  );
}

function BatchHistory() {
  const q = useQuery({ queryKey: ["imports"], queryFn: () => api<ImportBatch[]>("/imports") });
  return (
    <Section title="Lotes anteriores">
      {q.isPending ? (
        <BlockSkeleton lines={3} />
      ) : q.isError ? (
        <EmptyState title="Não foi possível carregar os lotes" />
      ) : (q.data ?? []).length === 0 ? (
        <EmptyState title="Nenhum lote importado ainda" />
      ) : (
        <TableWrap className="rounded-md border border-gray-200">
          <DataTable aria-label="Lotes de importação">
            <THead>
              <tr>
                <TH>Arquivo</TH>
                <TH>Origem</TH>
                <TH>Data</TH>
                <TH className="text-right">Linhas</TH>
                <TH className="text-right">Importadas</TH>
                <TH className="text-right">Duplicidades</TH>
                <TH className="text-right">Inválidas</TH>
                <TH>Status</TH>
              </tr>
            </THead>
            <tbody>
              {(q.data ?? []).map((b) => (
                <TR key={b.id}>
                  <TD className="font-medium">{b.filename}</TD>
                  <TD className="text-gray-800">{b.origin_label ?? "—"}</TD>
                  <TD className="whitespace-nowrap text-gray-700">{formatDateTime(b.created_at)}</TD>
                  <TD className="text-right tabular-nums">{formatInt(b.total_rows)}</TD>
                  <TD className="text-right tabular-nums">{formatInt(b.imported_rows)}</TD>
                  <TD className="text-right tabular-nums">{formatInt(b.duplicate_rows)}</TD>
                  <TD className="text-right tabular-nums">{formatInt(b.invalid_rows)}</TD>
                  <TD>
                    <Badge tone={b.status === "imported" ? "success" : b.status === "uploaded" ? "info" : "neutral"}>
                      {batchStatusLabel[b.status] ?? b.status}
                    </Badge>
                  </TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}
    </Section>
  );
}
