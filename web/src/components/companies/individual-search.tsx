"use client";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Loader2, Search, Zap } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import type { CompanyDetail, LocalSearchHit } from "@/lib/types";
import { formatCnpj } from "@/lib/format";
import { parseQuickInput } from "@/lib/company-input";
import { processingStatusLabel } from "@/lib/labels";
import { useDiscovery } from "./discovery-panel";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}

/**
 * Pesquisa individual: um campo (nome, site, CNPJ, telefone, cidade).
 * Sem correspondência, oferece "Iniciar descoberta" — cria a empresa e acompanha no painel.
 */
export function IndividualSearch({ variant = "topbar" }: { variant?: "topbar" | "page" }) {
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const q = useDebounced(text.trim(), 250);
  const router = useRouter();
  const { start } = useDiscovery();
  const wrapRef = useRef<HTMLDivElement>(null);

  const search = useQuery({
    queryKey: ["search-local", q],
    queryFn: () => api<LocalSearchHit[]>("/companies/search-local", { query: { q }, silent: true }),
    enabled: q.length >= 2,
  });

  const create = useMutation({
    mutationFn: (body: { name: string; cnpj?: string; website?: string }) =>
      api<CompanyDetail>("/companies", { method: "POST", body: { ...body, start_enrichment: true } }),
    onSuccess: (company) => {
      start(company.id, company.name);
      setOpen(false);
      setText("");
    },
    onError: (err) => {
      if (err instanceof ApiError && err.duplicateOf) {
        router.push(`/empresas/${err.duplicateOf.id}`);
      }
    },
  });

  useEffect(() => {
    function onDown(e: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);

  const hits = search.data ?? [];
  const showPanel = open && q.length >= 2;
  const parsed = parseQuickInput(text);

  const input = (
    <div className="relative">
      <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-gray-600" aria-hidden="true" />
      <input
        type="search"
        role="combobox"
        aria-expanded={showPanel}
        aria-controls="individual-search-results"
        aria-autocomplete="list"
        aria-label="Pesquisa individual de empresa"
        placeholder="Nome, site, CNPJ, telefone ou cidade"
        value={text}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === "Enter" && text.trim().length >= 2 && hits.length === 0 && !search.isFetching) {
            e.preventDefault();
            create.mutate(parsed);
          }
          if (e.key === "Escape") setOpen(false);
        }}
        className={cn(
          "h-8 w-full rounded-md border border-gray-300 bg-white pr-2.5 pl-8 text-[13px] placeholder:text-gray-500",
          "focus-visible:border-gray-900",
        )}
      />
    </div>
  );

  const panel = showPanel && (
    <div
      id="individual-search-results"
      className={cn(
        "absolute top-full right-0 left-0 z-40 mt-1 overflow-hidden rounded-md border border-gray-200 bg-white shadow-pop",
        variant === "topbar" && "min-w-[360px]",
      )}
    >
      {search.isFetching && hits.length === 0 ? (
        <p className="flex items-center gap-2 px-3 py-3 text-[13px] text-gray-700">
          <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> Buscando na base…
        </p>
      ) : hits.length > 0 ? (
        <ul className="max-h-72 overflow-y-auto py-1 scroll-thin">
          {hits.map((h) => (
            <li key={h.id}>
              <Link href={`/empresas/${h.id}`} onClick={() => setOpen(false)} className="flex flex-col gap-0.5 px-3 py-2 hover:bg-gray-50">
                <span className="text-[13px] font-medium text-gray-900">{h.name}</span>
                <span className="text-[12px] text-gray-700">
                  {[h.cnpj && formatCnpj(h.cnpj), h.city && `${h.city}${h.state ? `/${h.state}` : ""}`, processingStatusLabel[h.processing_status]]
                    .filter(Boolean)
                    .join(" · ")}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="space-y-2.5 p-3">
          <p className="text-[13px] text-gray-900">Nenhuma empresa na base com “{text.trim()}”.</p>
          <p className="text-[12.5px] text-gray-700">A descoberta busca CNPJ, site e sinais públicos. Você continua usando o sistema enquanto isso.</p>
          <Button variant="primary" size="sm" loading={create.isPending} onClick={() => create.mutate(parsed)} className="w-full">
            <Zap className="size-3.5" aria-hidden="true" />
            Iniciar descoberta
          </Button>
        </div>
      )}
      <div className="flex items-center justify-between border-t border-gray-200 bg-gray-50 px-3 py-2 text-[12px]">
        <span className="text-gray-700">{hits.length} resultado(s)</span>
        <Link href={`/empresas/nova?q=${encodeURIComponent(text.trim())}`} onClick={() => setOpen(false)} className="font-medium text-gray-900 hover:underline">
          Cadastro completo
        </Link>
      </div>
    </div>
  );

  if (variant === "page") {
    return (
      <div ref={wrapRef} className="relative">
        {input}
        {panel}
      </div>
    );
  }
  return (
    <div ref={wrapRef} className="relative w-[min(420px,40vw)]">
      {input}
      {panel}
    </div>
  );
}
