"use client";
import type { CompanyDetail, IntelligenceReport } from "@/lib/types";
import { ticketLabel, confidenceLabel } from "@/lib/labels";
import { formatCnpj, formatPct100 } from "@/lib/format";
import { EligibilityBadge } from "../cells";
import { PriorityBadge } from "@/components/ui/priority-badge";
import { Maturity } from "@/components/ui/score-bar";
import { Badge } from "@/components/ui/badge";
import { hostOf } from "@/lib/format";
import { ExternalLink } from "lucide-react";

/** Resumo executivo: lido em 30 segundos. Fica sempre no topo do dossiê. */
export function ExecutiveSummary({ company, report }: { company: CompanyDetail; report: IntelligenceReport | null }) {
  const c = company;
  const host = hostOf(c.website ?? c.domain);
  const why = report?.content?.hypotheses?.slice(0, 2) ?? [];
  const topCase = c.case_matches[0];
  const opening = report?.content?.suggested_opening || undefined;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h2 className="truncate text-[22px] leading-7 font-semibold tracking-tight text-gray-900">{c.name}</h2>
          <p className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-gray-700">
            {host && (
              <a href={c.website ?? `https://${host}`} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 font-medium text-gray-900 hover:underline">
                {host}
                <ExternalLink className="size-3" aria-hidden="true" />
                <span className="sr-only">(abre em nova aba)</span>
              </a>
            )}
            {c.segment && <span>{c.segment}{c.subsegment ? ` · ${c.subsegment}` : ""}</span>}
            {c.business_model && <span>Modelo: {c.business_model}</span>}
            {c.cnpj && <span className="font-mono text-[12.5px] tabular-nums">{formatCnpj(c.cnpj)}</span>}
          </p>
        </div>
        <div className="flex items-stretch gap-2">
          <ScoreBig value={c.score} provisional={!c.priority_is_final} />
          <div className="flex flex-col justify-between gap-2 rounded-md border border-gray-200 px-3 py-2">
            <span className="text-[12px] text-muted">Prioridade</span>
            <PriorityBadge priority={c.priority} />
          </div>
        </div>
      </div>

      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-[13px] sm:grid-cols-3 xl:grid-cols-6">
        <Fact label="Elegibilidade">
          <EligibilityBadge status={c.financial_status} />
        </Fact>
        <Fact label="Ticket">
          <span className="font-medium">{ticketLabel[c.ticket_potential]}</span>
        </Fact>
        <Fact label="Maturidade">
          <Maturity level={c.marketing_maturity ?? null} />
        </Fact>
        <Fact label="Completude">
          <span className="tabular-nums">{formatPct100(c.completeness * 100)}</span>
        </Fact>
        <Fact label="Confiança">
          <Badge tone={c.confidence === "alta" ? "success" : c.confidence === "media" ? "warning" : "neutral"}>
            {c.confidence ? confidenceLabel[c.confidence] : "—"}
          </Badge>
        </Fact>
        <Fact label="Cases compatíveis">
          <span className="tabular-nums">{c.cases_available}</span>
        </Fact>
      </dl>

      <div className="grid items-start gap-4 lg:grid-cols-2">
        <div className="border-l-[3px] border-v4-red bg-v4-red-tint py-3 pr-4 pl-4">
          <p className="text-[12px] font-medium text-gray-700">Oportunidade principal</p>
          <p className="mt-1 text-[15px] leading-6 font-medium text-gray-900">
            {c.primary_opportunity ?? "Ainda sem oportunidade identificada. Aguarde a análise ou adicione informações manuais."}
          </p>
        </div>
        <div className="space-y-3 text-[13px]">
          <div>
            <p className="text-[12px] font-medium text-gray-700">Por que prospectar</p>
            {why.length > 0 ? (
              <ul className="mt-1 list-disc space-y-1 pl-4 text-gray-900">
                {why.map((h, i) => (
                  <li key={`${h.hypothesis}-${i}`}>{h.hypothesis}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-gray-700">Inteligência comercial ainda não gerada.</p>
            )}
          </div>
          <div>
            <p className="text-[12px] font-medium text-gray-700">Case mais relevante</p>
            <p className="mt-1 text-gray-900">
              {topCase ? (
                <>
                  <span className="font-medium">{topCase.public_name ?? `Case #${topCase.case_id}`}</span>
                  {topCase.reason && <span className="text-gray-700"> — {topCase.reason}</span>}
                </>
              ) : (
                <span className="text-gray-700">Nenhum case suficientemente compatível</span>
              )}
            </p>
          </div>
          <div>
            <p className="text-[12px] font-medium text-gray-700">Direcionamento de abertura</p>
            <p className="mt-1 text-gray-900">{opening ?? <span className="text-gray-700">Disponível após a inteligência comercial.</span>}</p>
          </div>
        </div>
      </div>
    </div>
  );
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className="min-w-0">{children}</dd>
    </div>
  );
}

function ScoreBig({ value, provisional }: { value: number | null; provisional: boolean }) {
  return (
    <div className="flex min-w-[112px] flex-col justify-between rounded-md border border-gray-200 px-3 py-2">
      <span className="text-[12px] text-muted">Score{provisional && value != null ? " (provisório)" : ""}</span>
      <span className="font-mono text-[30px] leading-8 font-semibold text-gray-900 tabular-nums" aria-label={value == null ? "Score ainda não calculado" : `Score ${Math.round(value)} de 100`}>
        {value == null ? "—" : Math.round(value)}
      </span>
    </div>
  );
}


