"use client";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import type { DashboardData } from "@/lib/types";
import { formatDateTime, formatInt, formatPercent } from "@/lib/format";
import { priorityLabel, providerLabel } from "@/lib/labels";
import { Section } from "@/components/ui/page-header";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const PRIORITY_KEYS = ["A", "B", "C", "D"] as const;

export function AdminDashboard() {
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<DashboardData>("/dashboard") });
  if (q.isPending) return <div className="p-6"><BlockSkeleton lines={10} /></div>;
  if (q.isError) return <EmptyState title="Não foi possível carregar o painel" action={<Button onClick={() => q.refetch()}>Tentar novamente</Button>} />;
  const d = q.data;

  const prioData = PRIORITY_KEYS.map((p) => ({ prioridade: p, empresas: d.prioridade?.[p] ?? 0 }));
  const semPrioridade = d.prioridade?.sem_prioridade ?? 0;
  const goal = d.prontas.meta_diaria;
  const goalPct = goal ? Math.min(100, (d.prontas.hoje / goal) * 100) : 0;
  const topSegments = d.segmentos_top10 ?? [];
  const maxSeg = topSegments[0]?.empresas || 1;
  const kpis: { label: string; value: number; hint?: string }[] = [
    { label: "Importadas", value: d.empresas.importadas },
    { label: "Elegíveis", value: d.empresas.elegiveis, hint: "elegível confirmado ou provável" },
    { label: "Desqualificadas", value: d.empresas.desqualificadas },
    { label: "Prontas", value: d.prontas.total },
    { label: "Em processamento", value: d.em_processamento },
    { label: "Falhas (24 h)", value: d.falhas_24h.total },
  ];

  return (
    <div className="space-y-7 p-6">
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-gray-200 bg-gray-200 xl:grid-cols-6">
        {kpis.map((k) => (
          <div key={k.label} className="bg-white px-4 py-3">
            <dt className="text-[12.5px] text-gray-700">{k.label}</dt>
            <dd className="mt-1 font-mono text-[26px] leading-8 font-semibold tabular-nums text-gray-900">{formatInt(k.value)}</dd>
            {k.hint && <p className="text-[12px] text-muted">{k.hint}</p>}
          </div>
        ))}
      </dl>

      <div className="grid gap-7 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <Section
          title="Empresas por prioridade"
          description={semPrioridade ? `Contagem atual na base. Sem prioridade: ${formatInt(semPrioridade)}.` : "Contagem atual na base."}
        >
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={prioData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke="#e5e5e5" />
                <XAxis dataKey="prioridade" tickFormatter={(p: string) => priorityLabel[p as "A"]} tick={{ fill: "#404040", fontSize: 12 }} tickLine={false} axisLine={{ stroke: "#d4d4d4" }} />
                <YAxis allowDecimals={false} tick={{ fill: "#404040", fontSize: 12 }} tickLine={false} axisLine={false} width={40} />
                <Tooltip cursor={{ fill: "#f5f5f5" }} contentStyle={{ fontSize: 12, borderRadius: 6, border: "1px solid #e5e5e5", boxShadow: "none" }} />
                <Bar dataKey="empresas" name="Empresas" fill="#141414" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>

        <Section title="Top segmentos">
          {topSegments.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhum segmento informado ainda.</p>
          ) : (
            <ol className="divide-y divide-gray-200 border-y border-gray-200 text-[13px]">
              {topSegments.map((s, i) => (
                <li key={s.segmento} className="grid grid-cols-[24px_minmax(0,1fr)_56px] items-center gap-3 py-2">
                  <span className="font-mono text-gray-600 tabular-nums">{i + 1}</span>
                  <div className="min-w-0">
                    <p className="truncate text-gray-900">{s.segmento}</p>
                    <div className="mt-1 h-1.5 rounded-full bg-gray-100">
                      <div className="h-1.5 rounded-full bg-gray-900" style={{ width: `${(s.empresas / maxSeg) * 100}%` }} />
                    </div>
                  </div>
                  <span className="text-right font-mono tabular-nums">{formatInt(s.empresas)}</span>
                </li>
              ))}
            </ol>
          )}
        </Section>
      </div>

      <div className="grid gap-7 xl:grid-cols-3">
        <Section title="Consumo de IA hoje" description="Requisições e tokens por provedor e modelo.">
          {d.consumo_hoje.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhum consumo registrado hoje.</p>
          ) : (
            <ul className="space-y-3 text-[13px]">
              {d.consumo_hoje.map((t, i) => (
                <li key={`${t.provedor}-${t.modelo}-${i}`}>
                  <div className="flex justify-between gap-2">
                    <span className="font-mono text-[12.5px] text-gray-900">{providerLabel[t.provedor] ?? t.provedor} · {t.modelo}</span>
                    <span className="tabular-nums text-gray-800">{formatInt(t.requisicoes)} req.</span>
                  </div>
                  <p className="text-[12px] text-muted tabular-nums">
                    {formatInt(t.tokens_in)} tokens de entrada · {formatInt(t.tokens_out)} de saída
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Section title="Prontas hoje vs. meta">
          <p className="font-mono text-[26px] leading-8 font-semibold tabular-nums">
            {formatInt(d.prontas.hoje)} <span className="text-[14px] font-normal text-gray-700">de {formatInt(goal)}</span>
          </p>
          <div className="mt-3 h-2 rounded-sm bg-gray-100" role="meter" aria-label="Progresso da meta diária" aria-valuenow={Math.round(goalPct)} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-2 rounded-sm bg-v4-red-dark" style={{ width: `${goalPct}%` }} />
          </div>
          <p className="mt-3 text-[12.5px] text-gray-700">
            Tempo médio de processamento:{" "}
            <span className="font-medium text-gray-900">
              {d.tempo_medio_processamento_s == null ? "—" : `${formatInt(Math.round(d.tempo_medio_processamento_s))} s`}
            </span>
          </p>
          <p className="mt-1 text-[12.5px] text-gray-700">
            Laboratório: taxa de aprovação{" "}
            <span className="font-medium text-gray-900">{formatPercent(d.laboratorio.taxa_aprovacao)}</span> em {formatInt(d.laboratorio.total_revisoes)} revisões
          </p>
          {d.laboratorio.aviso && <p className="mt-1 text-[12px] text-muted">{d.laboratorio.aviso}</p>}
        </Section>

        <Section title="Limites de IA">
          {d.limites_ia.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhum limite de provedor registrado.</p>
          ) : (
            <ul className="space-y-3 text-[13px]">
              {d.limites_ia.map((l) => (
                <li key={l.chave} className="border-b border-gray-100 pb-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[12px] text-gray-900">{l.chave}</span>
                    <span className={cn("text-[12px]", l.bloqueado_ate ? "font-medium text-danger-ink" : "text-gray-700")}>
                      {l.bloqueado_ate ? `Bloqueado até ${formatDateTime(l.bloqueado_ate)}` : "Liberado"}
                    </span>
                  </div>
                  <p className="text-[12px] text-muted tabular-nums">
                    Requisições restantes: {l.restante_requisicoes ?? "—"} · tokens restantes: {l.restante_tokens == null ? "—" : formatInt(l.restante_tokens)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>

      {d.falhas_24h.recentes.length > 0 && (
        <Section title="Falhas recentes (24 h)">
          <ul className="divide-y divide-gray-100 text-[13px]">
            {d.falhas_24h.recentes.map((f, i) => (
              <li key={`${f.em}-${i}`} className="grid grid-cols-[160px_160px_minmax(0,1fr)] gap-3 py-2">
                <span className="text-gray-700 tabular-nums">{formatDateTime(f.em)}</span>
                <span className="font-mono text-[12px] text-gray-900">{f.estagio}</span>
                <span className="truncate text-danger-ink">{f.erro || "—"}</span>
              </li>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}
