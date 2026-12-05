"use client";
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Check, Loader2, X } from "lucide-react";
import { api } from "@/lib/api";
import type { CompanyDetail } from "@/lib/types";
import { processingStatusLabel } from "@/lib/labels";
import { TERMINAL_STATUSES } from "@/lib/company-input";
import { StageChips } from "@/components/ui/stage-chips";
import { Button } from "@/components/ui/button";
import { infoStageStates } from "@/lib/stages";

interface Job {
  id: string;
  name: string;
}

interface DiscoveryCtx {
  start: (id: string, name: string) => void;
}

const Ctx = createContext<DiscoveryCtx | null>(null);

export function useDiscovery(): DiscoveryCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useDiscovery fora do DiscoveryProvider");
  return ctx;
}

/**
 * Descobertas em andamento. Não bloqueia a interface: cada item faz polling
 * (GET /api/companies/{id} a cada 4s) até um estado terminal.
 */
export function DiscoveryProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Job[]>([]);

  const start = useCallback((id: string, name: string) => {
    setJobs((prev) => (prev.some((j) => j.id === id) ? prev : [{ id, name }, ...prev].slice(0, 5)));
  }, []);

  const value = useMemo(() => ({ start }), [start]);

  return (
    <Ctx.Provider value={value}>
      {children}
      {jobs.length > 0 && (
        <section
          aria-label="Descobertas em andamento"
          className="fixed right-4 bottom-4 z-40 flex w-[360px] max-w-[calc(100vw-2rem)] flex-col gap-2"
        >
          {jobs.map((job) => (
            <JobCard key={job.id} job={job} onClose={() => setJobs((p) => p.filter((j) => j.id !== job.id))} />
          ))}
        </section>
      )}
    </Ctx.Provider>
  );
}

function JobCard({ job, onClose }: { job: Job; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["company", job.id],
    queryFn: () => api<CompanyDetail>(`/companies/${job.id}`, { silent: true }),
    refetchInterval: (query) => {
      const status = query.state.data?.processing_status;
      return status && TERMINAL_STATUSES.includes(status as (typeof TERMINAL_STATUSES)[number]) ? false : 4000;
    },
  });
  const c = q.data;
  const done = c && TERMINAL_STATUSES.includes(c.processing_status as (typeof TERMINAL_STATUSES)[number]);

  return (
    <article className="rounded-md border border-gray-300 bg-white p-3 shadow-pop" aria-live="polite">
      <div className="flex items-start gap-2">
        <div className="mt-0.5 text-gray-700">
          {done ? <Check className="size-4 text-success" aria-hidden="true" /> : <Loader2 className="size-4 animate-spin" aria-hidden="true" />}
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13px] font-medium text-gray-900">{job.name}</p>
          <p className="text-[12px] text-gray-700">
            {c ? processingStatusLabel[c.processing_status] : "Iniciando descoberta…"}
            {c?.score != null && done ? ` · score ${Math.round(c.score)}` : ""}
          </p>
        </div>
        <button type="button" onClick={onClose} aria-label="Ocultar progresso" className="rounded-sm p-1 text-gray-600 hover:bg-gray-100">
          <X className="size-3.5" aria-hidden="true" />
        </button>
      </div>
      {c && (
        <div className="mt-2">
          <StageChips states={infoStageStates(c)} hasManual={c.has_manual_info} />
        </div>
      )}
      <div className="mt-2 flex justify-end">
        <Link href={`/empresas/${job.id}`} className="text-[12.5px] font-medium text-v4-red-dark hover:underline">
          Abrir dossiê
        </Link>
        {!done && (
          <Button variant="ghost" size="sm" className="ml-auto" onClick={() => q.refetch()}>
            Atualizar agora
          </Button>
        )}
      </div>
    </article>
  );
}
