"use client";
import { useQuery } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "@/lib/api";
import type { DashboardData } from "@/lib/types";
import { formatInt, formatPercent } from "@/lib/format";
import { stageLabel, priorityLabel } from "@/lib/labels";
import { Section } from "@/components/ui/page-header";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { EmptyState } from "@/components/ui/empty-state";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function AdminDashboard() {
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<DashboardData>("/dashboard") });
  if (q.isPending) return <div className="p-6"><BlockSkeleton lines={10} /></div>;
  if (q.isError) return <EmptyState title="Não foi possível carregar o painel" action={<Button onClick={() => q.refetch()}>Tentar novamente</Button>} />;
  const d = q.data;
  const prioData = (["A", "B", "C", "D"] as const).map((p) => ({ prioridade: p, empresas: d.by_priority[p] ?? 0 }));
  const goalPct = d.ready_today.goal ? Math.min(100, (d.ready_today.done / d.ready_today.goal) * 100) : 0;

  return (
    <div className="space-y-7 p-6">
      <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-md border border-gray-200 bg-gray-200 xl:grid-cols-4">
        {d.kpis.map((k) => (
          <div key={k.label} className="bg-white px-4 py-3">
            <dt className="text-[12.5px] text-gray-700">{k.label}</dt>
            <dd className="mt-1 font-mono text-[26px] leading-8 font-semibold tabular-nums text-gray-900">
              {formatInt(k.value)}
              {k.unit && <span className="ml-1 text-[14px] font-normal text-gray-700">{k.unit}</span>}
            </dd>
            {k.hint && <p className="text-[12px] text-muted">{k.hint}</p>}
          </div>
        ))}
      </dl>

      <div className="grid gap-7 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <Section title="Empresas por prioridade" description="Contagem atual na base.">
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={prioData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                <CartesianGrid vertical={false} stroke="#e5e5e5" />
                <XAxis dataKey="prioridade" tickFormatter={(p: string) => priorityLabel[p as "A"]} tick={{ fill: "#404040", fontSize: 12 }} tickLine={false} axisLine={{ stroke: "#d4d4d4" }} />
                <YAxis tick={{ fill: "#404040", fontSize: 12 }} tickLine={false} axisLine={false} width={40} />
                <Tooltip cursor={{ fill: "#f5f5f5" }} contentStyle={{ fontSize: 12, borderRadius: 6, border: "1px solid #e5e5e5", boxShadow: "none" }} />
                <Bar dataKey="empresas" name="Empresas" fill="#141414" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Section>

        <Section title="Top segmentos">
          <ol className="divide-y divide-gray-200 border-y border-gray-200 text-[13px]">
            {d.top_segments.map((s, i) => {
              const max = d.top_segments[0]?.count || 1;
              return (
                <li key={s.segment} className="grid grid-cols-[24px_minmax(0,1fr)_56px] items-center gap-3 py-2">
                  <span className="font-mono text-gray-600 tabular-nums">{i + 1}</span>
                  <div className="min-w-0">
                    <p className="truncate text-gray-900">{s.segment}</p>
                    <div className="mt-1 h-1.5 rounded-full bg-gray-100">
                      <div className="h-1.5 rounded-full bg-gray-900" style={{ width: `${(s.count / max) * 100}%` }} />
                    </div>
                  </div>
                  <span className="text-right font-mono tabular-nums">{formatInt(s.count)}</span>
                </li>
              );
            })}
          </ol>
        </Section>
      </div>

      <div className="grid gap-7 xl:grid-cols-3">
        <Section title="Consumo de tokens hoje" description="Uso por modelo frente ao limite diário.">
          <ul className="space-y-3 text-[13px]">
            {d.tokens_today.map((t) => {
              const pct = t.limit ? Math.min(100, (t.used / t.limit) * 100) : 0;
              return (
                <li key={t.model}>
                  <div className="flex justify-between gap-2">
                    <span className="font-mono text-[12.5px] text-gray-900">{t.model}</span>
                    <span className="tabular-nums text-gray-800">
                      {formatInt(t.used)} / {formatInt(t.limit)} <span className="text-muted">({formatPercent(pct / 100)})</span>
                    </span>
                  </div>
                  <div className="mt-1.5 h-2 rounded-sm bg-gray-100" role="meter" aria-label={`Consumo de ${t.model}`} aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
                    <div className={cn("h-2 rounded-sm", pct >= 90 ? "bg-danger" : pct >= 70 ? "bg-warning" : "bg-gray-900")} style={{ width: `${pct}%` }} />
                  </div>
                </li>
              );
            })}
          </ul>
        </Section>

        <Section title="Prontas hoje vs. meta">
          <p className="font-mono text-[26px] leading-8 font-semibold tabular-nums">
            {formatInt(d.ready_today.done)} <span className="text-[14px] font-normal text-gray-700">de {formatInt(d.ready_today.goal)}</span>
          </p>
          <div className="mt-3 h-2 rounded-sm bg-gray-100" role="meter" aria-label="Progresso da meta diária" aria-valuenow={Math.round(goalPct)} aria-valuemin={0} aria-valuemax={100}>
            <div className="h-2 rounded-sm bg-v4-red-dark" style={{ width: `${goalPct}%` }} />
          </div>
          <p className="mt-3 text-[12.5px] text-gray-700">Taxa de aprovação na revisão: <span className="font-medium text-gray-900">{formatPercent(d.approval_rate)}</span></p>
        </Section>

        <Section title="Falhas por etapa">
          {d.failures.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma falha nas últimas 24 horas.</p>
          ) : (
            <ul className="space-y-2 text-[13px]">
              {d.failures.map((f) => (
                <li key={f.stage} className="flex justify-between border-b border-gray-100 pb-2">
                  <span>{stageLabel[f.stage]}</span>
                  <span className="font-mono font-medium tabular-nums text-danger-ink">{formatInt(f.count)}</span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
    </div>
  );
}
