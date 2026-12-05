"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { CompanyHistory } from "@/lib/types";
import { formatDateTime } from "@/lib/format";
import { processingStatusLabel } from "@/lib/labels";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { Section } from "@/components/ui/page-header";
import { PriorityBadge } from "@/components/ui/priority-badge";

export function HistoryTab({ companyId }: { companyId: string }) {
  const q = useQuery({ queryKey: ["company", companyId, "history"], queryFn: () => api<CompanyHistory>(`/companies/${companyId}/history`) });
  if (q.isPending) return <BlockSkeleton lines={5} />;
  if (q.isError) return <EmptyState title="Não foi possível carregar o histórico" action={undefined} />;
  const h = q.data;
  return (
    <div className="grid gap-7 lg:grid-cols-2">
      <Section title="Score e prioridade">
        {h.score.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhuma alteração registrada.</p>
        ) : (
          <ol className="relative space-y-3 border-l border-gray-200 pl-4 text-[13px]">
            {[...h.score].reverse().map((s, i) => (
              <li key={`${s.at}-${i}`}>
                <p className="tabular-nums text-gray-700">{formatDateTime(s.at)}</p>
                <p className="text-gray-900">
                  Score <span className="font-mono font-medium">{s.score == null ? "—" : Math.round(s.score)}</span> · prioridade <PriorityBadge priority={s.priority} />
                </p>
                <p className="text-[12.5px] text-gray-700">{s.reason}</p>
              </li>
            ))}
          </ol>
        )}
      </Section>
      <Section title="Status de processamento">
        {h.status.length === 0 ? (
          <p className="text-[13px] text-gray-700">Nenhuma mudança de status.</p>
        ) : (
          <ol className="relative space-y-3 border-l border-gray-200 pl-4 text-[13px]">
            {[...h.status].reverse().map((s, i) => (
              <li key={`${s.at}-${i}`}>
                <p className="tabular-nums text-gray-700">{formatDateTime(s.at)}</p>
                <p className="text-gray-900">
                  {s.from ? `${processingStatusLabel[s.from]} → ` : ""}
                  <span className="font-medium">{processingStatusLabel[s.to]}</span>
                </p>
                {s.reason && <p className="text-[12.5px] text-gray-700">{s.reason}</p>}
              </li>
            ))}
          </ol>
        )}
      </Section>
    </div>
  );
}
