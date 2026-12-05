"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, RotateCcw, Ban } from "lucide-react";
import { api } from "@/lib/api";
import type { Page, ProcessingOverview, ProcessingUsage, Stage, TaskRow, TaskStatus } from "@/lib/types";
import { formatDateTime, formatInt } from "@/lib/format";
import { providerLabel, stageLabel, taskStatusLabel } from "@/lib/labels";
import { Button } from "@/components/ui/button";
import { Badge, StatusDot, type Tone } from "@/components/ui/badge";
import { Select, Input } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { Pagination } from "@/components/ui/pagination";
import { TableSkeleton, BlockSkeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { useSettings, num } from "./shared";
import { SettingsCard } from "./settings-card";

const taskTone: Record<TaskStatus, Tone> = {
  queued: "info",
  running: "info",
  done: "success",
  failed: "danger",
  waiting_quota: "warning",
  cancelled: "neutral",
};

export function ProcessingAdmin() {
  const qc = useQueryClient();
  const overview = useQuery({ queryKey: ["processing", "overview"], queryFn: () => api<ProcessingOverview>("/processing/overview") });
  const usage = useQuery({ queryKey: ["processing", "usage"], queryFn: () => api<ProcessingUsage>("/processing/usage") });
  const settings = useSettings();

  const pause = useMutation({
    mutationFn: (paused: boolean) => api(`/processing/${paused ? "pause" : "resume"}`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["processing"] }),
  });

  const o = overview.data;
  const s = settings.data ?? {};

  return (
    <div className="space-y-7 p-6">
      <Section
        title="Situação da fila"
        description={o ? (o.paused ? "Processamento pausado. Nenhuma tarefa nova é iniciada." : "Processamento ativo.") : undefined}
        actions={
          o && (
            <Button variant={o.paused ? "primary" : "secondary"} loading={pause.isPending} onClick={() => pause.mutate(!o.paused)}>
              {o.paused ? <Play className="size-3.5" aria-hidden="true" /> : <Pause className="size-3.5" aria-hidden="true" />}
              {o.paused ? "Retomar" : "Pausar"} processamento
            </Button>
          )
        }
      >
        {overview.isPending ? (
          <BlockSkeleton lines={3} />
        ) : overview.isError ? (
          <EmptyState title="Não foi possível carregar a fila" action={<Button onClick={() => overview.refetch()}>Tentar novamente</Button>} />
        ) : (
          <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-gray-200 bg-gray-200 sm:grid-cols-3 xl:grid-cols-6">
            {(Object.keys(taskStatusLabel) as TaskStatus[]).map((st) => (
              <div key={st} className="bg-white px-3 py-2.5">
                <dt className="text-[12px] text-gray-700">{taskStatusLabel[st]}</dt>
                <dd className="font-mono text-[20px] leading-7 font-semibold tabular-nums">{formatInt(o!.tasks_by_status[st] ?? 0)}</dd>
              </div>
            ))}
          </dl>
        )}
      </Section>

      <div className="grid gap-7 xl:grid-cols-[minmax(0,1fr)_340px]">
        <TasksTable />
        <Section title="Limites e meta diária" description="Valores editáveis. Alterações valem a partir da próxima tarefa.">
          {settings.isPending ? (
            <BlockSkeleton lines={4} />
          ) : (
            <SettingsCard
              fields={[
                { key: "processamento.limite_diario_groq", label: "Limite diário de tokens (Groq)", type: "number", value: num(s["processamento.limite_diario_groq"]) },
                { key: "processamento.meta_diaria_prontas", label: "Meta diária de empresas prontas", type: "number", value: num(s["processamento.meta_diaria_prontas"]) },
                { key: "processamento.concorrencia", label: "Tarefas simultâneas", type: "number", value: num(s["processamento.concorrencia"], 2) },
              ]}
            />
          )}
          <p className="mt-3 text-[12px] text-muted">Pausa e retomada não apagam tarefas. Tarefas em execução terminam o passo atual.</p>
        </Section>
      </div>

      <div className="grid gap-7 xl:grid-cols-2">
        <Section title="Consumo por provedor e modelo (14 dias)">
          {usage.isPending ? (
            <BlockSkeleton lines={5} />
          ) : (
            <TableWrap maxHeight="320px" className="rounded-md border border-gray-200">
              <DataTable aria-label="Consumo por provedor e modelo">
                <THead>
                  <tr>
                    <TH>Dia</TH>
                    <TH>Provedor</TH>
                    <TH>Modelo</TH>
                    <TH className="text-right">Chamadas</TH>
                    <TH className="text-right">Tokens (ent./saída)</TH>
                    <TH className="text-right">Custo</TH>
                  </tr>
                </THead>
                <tbody>
                  {(usage.data?.rows ?? []).map((r, i) => (
                    <TR key={`${r.day}-${r.model}-${i}`}>
                      <TD className="tabular-nums">{r.day}</TD>
                      <TD>{providerLabel[r.provider] ?? r.provider}</TD>
                      <TD className="font-mono text-[12.5px]">{r.model}</TD>
                      <TD className="text-right tabular-nums">{formatInt(r.calls)}</TD>
                      <TD className="text-right tabular-nums">{formatInt(r.tokens_in)} / {formatInt(r.tokens_out)}</TD>
                      <TD className="text-right tabular-nums">{r.cost_brl.toLocaleString("pt-BR", { style: "currency", currency: "BRL" })}</TD>
                    </TR>
                  ))}
                </tbody>
              </DataTable>
            </TableWrap>
          )}
        </Section>
        <Section title="Limitador de taxa" description="Estado atual por provedor. Cota esgotada reagenda a tarefa; não gera custo.">
          <ul className="divide-y divide-gray-200 border-y border-gray-200">
            {(usage.data?.rate_limiter ?? []).map((r) => (
              <li key={r.provider} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <StatusDot
                  tone={r.state === "ok" ? "success" : r.state === "limitado" ? "warning" : "danger"}
                  label={`${providerLabel[r.provider] ?? r.provider}: ${r.state === "ok" ? "dentro do limite" : r.state === "limitado" ? "limitado" : "pausado"}`}
                />
                {r.retry_at && <span className="text-[12.5px] text-gray-700">nova tentativa às {formatDateTime(r.retry_at)}</span>}
              </li>
            ))}
          </ul>
          <h4 className="mt-5 mb-2 text-[13px] font-semibold">Uso frente aos limites</h4>
          <ul className="space-y-2 text-[13px]">
            {(usage.data?.limits ?? []).map((l) => (
              <li key={`${l.provider}-${l.model}`} className="flex justify-between gap-2">
                <span className="font-mono text-[12.5px]">{l.model}</span>
                <span className="tabular-nums">
                  {formatInt(l.used)} / {formatInt(l.limit)} por {l.window}
                </span>
              </li>
            ))}
          </ul>
        </Section>
      </div>
    </div>
  );
}

function TasksTable() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("");
  const [stage, setStage] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [page, setPage] = useState(1);
  const [cancelTarget, setCancelTarget] = useState<TaskRow | null>(null);
  const query = { status: status || undefined, stage: stage || undefined, company_id: companyId || undefined, page, page_size: 25 };
  const list = useQuery({
    queryKey: ["processing", "tasks", query],
    queryFn: () => api<Page<TaskRow>>("/processing/tasks", { query }),
    placeholderData: (prev) => prev,
  });
  const act = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "retry" | "cancel" }) => api(`/processing/tasks/${id}/${action}`, { method: "POST" }),
    onSuccess: () => {
      setCancelTarget(null);
      qc.invalidateQueries({ queryKey: ["processing"] });
    },
  });

  return (
    <Section title="Tarefas">
      <div className="mb-3 flex flex-wrap gap-2">
        <Select aria-label="Filtrar por status" className="w-44" placeholder="Todos os status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }} options={(Object.keys(taskStatusLabel) as TaskStatus[]).map((k) => ({ value: k, label: taskStatusLabel[k] }))} />
        <Select aria-label="Filtrar por etapa" className="w-48" placeholder="Todas as etapas" value={stage} onChange={(e) => { setStage(e.target.value); setPage(1); }} options={(Object.keys(stageLabel) as Stage[]).map((k) => ({ value: k, label: stageLabel[k] }))} />
        <Input aria-label="Filtrar por ID da empresa" placeholder="ID da empresa" className="w-56 font-mono" value={companyId} onChange={(e) => { setCompanyId(e.target.value); setPage(1); }} />
      </div>
      {list.isPending ? (
        <TableSkeleton rows={6} cols={6} />
      ) : (list.data?.items ?? []).length === 0 ? (
        <EmptyState title="Nenhuma tarefa com esses filtros" />
      ) : (
        <TableWrap className="rounded-md border border-gray-200">
          <DataTable aria-label="Tarefas de processamento">
            <THead>
              <tr>
                <TH>Empresa</TH>
                <TH>Etapa</TH>
                <TH>Status</TH>
                <TH className="text-right">Tentativas</TH>
                <TH>Provedor / modelo</TH>
                <TH>Último erro</TH>
                <TH>Ações</TH>
              </tr>
            </THead>
            <tbody>
              {list.data!.items.map((t) => (
                <TR key={t.id}>
                  <TD className="max-w-[180px] truncate font-medium">{t.company_name}</TD>
                  <TD>{stageLabel[t.stage]}</TD>
                  <TD>
                    <Badge tone={taskTone[t.status]}>{taskStatusLabel[t.status]}</Badge>
                  </TD>
                  <TD className="text-right tabular-nums">{t.attempts}</TD>
                  <TD className="text-[12.5px] text-gray-700">{[t.provider && providerLabel[t.provider], t.model].filter(Boolean).join(" · ") || "—"}</TD>
                  <TD className="max-w-[220px] truncate text-[12.5px] text-danger-ink" title={t.last_error ?? undefined}>{t.last_error ?? "—"}</TD>
                  <TD>
                    <div className="flex gap-1">
                      {(t.status === "failed" || t.status === "cancelled") && (
                        <Button variant="ghost" size="sm" onClick={() => act.mutate({ id: t.id, action: "retry" })} aria-label={`Tentar de novo ${t.company_name}`}>
                          <RotateCcw className="size-3.5" aria-hidden="true" /> Repetir
                        </Button>
                      )}
                      {(t.status === "queued" || t.status === "waiting_quota" || t.status === "running") && (
                        <Button variant="ghost" size="sm" onClick={() => setCancelTarget(t)} aria-label={`Cancelar tarefa de ${t.company_name}`}>
                          <Ban className="size-3.5" aria-hidden="true" /> Cancelar
                        </Button>
                      )}
                    </div>
                  </TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
          {list.data && <Pagination page={page} pageSize={25} total={list.data.total} onPageChange={setPage} />}
        </TableWrap>
      )}
      <ConfirmDialog
        open={!!cancelTarget}
        onClose={() => setCancelTarget(null)}
        onConfirm={() => cancelTarget && act.mutate({ id: cancelTarget.id, action: "cancel" })}
        loading={act.isPending}
        danger
        title="Cancelar esta tarefa?"
        confirmLabel="Cancelar tarefa"
        description={<>A etapa <span className="font-medium">{cancelTarget && stageLabel[cancelTarget.stage]}</span> de {cancelTarget?.company_name} não será concluída. Você pode repeti-la depois.</>}
      />
    </Section>
  );
}
