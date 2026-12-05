"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { CompanyHistory, ProcessingStatus } from "@/lib/types";
import { formatDateTime } from "@/lib/format";
import { processingStatusLabel } from "@/lib/labels";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { Section } from "@/components/ui/page-header";
import { PriorityBadge } from "@/components/ui/priority-badge";

const statusName = (v: string | null): string =>
  v == null ? "—" : (processingStatusLabel[v as ProcessingStatus] ?? v.replace(/_/g, " "));

/** Histórico vem do backend do mais recente para o mais antigo. */
export function HistoryTab({ companyId }: { companyId: string }) {
  const q = useQuery({ queryKey: ["company", companyId, "history"], queryFn: () => api<CompanyHistory>(`/companies/${companyId}/history`) });
  if (q.isPending) return <BlockSkeleton lines={5} />;
  if (q.isError) return <EmptyState title="Não foi possível carregar o histórico" />;
  const h = q.data;
  return (
    <div className="grid gap-7 lg:grid-cols-2">
      <Section title="Score e prioridade">
        {h.score.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhuma alteração registrada.</p>
        ) : (
          <ol className="relative space-y-3 border-l border-gray-200 pl-4 text-[13px]">
            {h.score.map((s, i) => (
              <li key={`${s.at}-${i}`}>
                <p className="tabular-nums text-gray-700">{formatDateTime(s.at)}</p>
                <p className="text-gray-900">
                  Score <span className="font-mono font-medium">{s.score == null ? "—" : Math.round(s.score)}</span> · prioridade <PriorityBadge priority={s.priority} />
                </p>
                <p className="text-[12.5px] text-gray-700">{s.reason ?? "—"}</p>
              </li>
            ))}
          </ol>
        )}
      </Section>
      <Section title="Mudanças de status">
        {h.status.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhuma mudança de status.</p>
        ) : (
          <ol className="relative space-y-3 border-l border-gray-200 pl-4 text-[13px]">
            {h.status.map((s, i) => (
              <li key={`${s.at}-${i}`}>
                <p className="tabular-nums text-gray-700">{formatDateTime(s.at)}</p>
                <p className="text-gray-900">
                  {s.field !== "processing_status" && <span className="text-gray-700">{s.field}: </span>}
                  {s.old_value ? `${statusName(s.old_value)} → ` : ""}
                  <span className="font-medium">{statusName(s.new_value)}</span>
                </p>
                <p className="text-[12.5px] text-gray-700">
                  {[s.reason, s.actor && `por ${s.actor}`].filter(Boolean).join(" · ") || null}
                </p>
              </li>
            ))}
          </ol>
        )}
      </Section>
    </div>
  );
}
