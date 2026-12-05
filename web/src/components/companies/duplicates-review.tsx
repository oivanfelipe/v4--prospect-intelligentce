"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { GitMerge, Split } from "lucide-react";
import { api } from "@/lib/api";
import type { DuplicateCandidate } from "@/lib/types";
import { formatCnpj, hostOf } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { Badge } from "@/components/ui/badge";
import Link from "next/link";

export function DuplicatesReview() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["duplicates"], queryFn: () => api<DuplicateCandidate[]>("/duplicates") });
  const resolve = useMutation({
    mutationFn: (p: { id: number; action: "merge" | "distinct"; keep_id?: string }) =>
      api(`/duplicates/${p.id}/resolve`, { method: "POST", body: { action: p.action, keep_id: p.keep_id } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["duplicates"] }),
  });

  if (q.isPending) return <BlockSkeleton lines={6} />;
  if (q.isError) return <EmptyState title="Não foi possível carregar as duplicidades" action={<Button onClick={() => q.refetch()}>Tentar novamente</Button>} />;
  if (!q.data?.length)
    return <EmptyState title="Nenhuma duplicidade pendente" description="Quando uma importação ou cadastro parecer repetido, o par aparece aqui para decisão." action={<Link href="/empresas" className="text-[13px] underline">Voltar para empresas</Link>} />;

  return (
    <ul className="divide-y divide-gray-200 border-y border-gray-200">
      {q.data.map((d) => (
        <li key={d.id} className="grid gap-4 py-4 lg:grid-cols-[minmax(0,1fr)_auto]">
          <div className="grid gap-3 md:grid-cols-2">
            {[d.company_a, d.company_b].map((side, i) => (
              <div key={side.id} className="min-w-0 rounded-md border border-gray-200 px-3 py-2.5">
                <p className="text-[12px] text-muted">{i === 0 ? "Registro A" : "Registro B"}</p>
                <Link href={`/empresas/${side.id}`} className="block truncate text-[14px] font-medium text-gray-900 hover:underline">
                  {side.name}
                </Link>
                <p className="truncate text-[12.5px] text-gray-700">
                  {[side.cnpj && formatCnpj(side.cnpj), hostOf(side.domain), side.city].filter(Boolean).join(" · ") || "Sem CNPJ, site ou cidade"}
                </p>
              </div>
            ))}
            <p className="text-[12.5px] text-gray-800 md:col-span-2">
              <Badge tone="warning">Similaridade {Math.round(d.similarity * 100)}%</Badge> <span className="ml-1">{d.reasons.join("; ")}</span>
            </p>
          </div>
          <div className="flex flex-col items-stretch gap-2 lg:w-56">
            <Button variant="primary" size="sm" loading={resolve.isPending} onClick={() => resolve.mutate({ id: d.id, action: "merge", keep_id: d.company_a.id })}>
              <GitMerge className="size-3.5" aria-hidden="true" /> Mesclar, manter A
            </Button>
            <Button variant="secondary" size="sm" loading={resolve.isPending} onClick={() => resolve.mutate({ id: d.id, action: "merge", keep_id: d.company_b.id })}>
              <GitMerge className="size-3.5" aria-hidden="true" /> Mesclar, manter B
            </Button>
            <Button variant="ghost" size="sm" onClick={() => resolve.mutate({ id: d.id, action: "distinct" })}>
              <Split className="size-3.5" aria-hidden="true" /> São empresas distintas
            </Button>
          </div>
        </li>
      ))}
    </ul>
  );
}
