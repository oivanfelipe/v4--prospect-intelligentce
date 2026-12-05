"use client";
import { useCallback, useMemo } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { Upload, UserPlus } from "lucide-react";
import { FILTER_KEYS, DEFAULT_SORT, parseListParams, type CompanyListParams } from "@/lib/company-filters";
import { PageHeader } from "@/components/ui/page-header";
import { Sheet } from "@/components/ui/overlay";
import { DossierView } from "./dossier/dossier-view";
import { CompaniesTable } from "./companies-table";
import { IndividualSearch } from "./individual-search";

type Patch = Partial<CompanyListParams> & { filterKey?: string; filterValue?: string; clearFilters?: boolean };

/** Lista de empresas com estado na URL. Clique na linha abre o dossiê em painel lateral (?dossie=id). */
export function CompaniesPage() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const params = useMemo(() => parseListParams(sp), [sp]);
  const dossieId = sp.get("dossie");

  const writeUrl = useCallback(
    (mutate: (next: URLSearchParams) => void) => {
      const next = new URLSearchParams(sp.toString());
      mutate(next);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [sp, pathname, router],
  );

  const onParams = useCallback(
    (patch: Patch) => {
      writeUrl((next) => {
        if (patch.clearFilters) FILTER_KEYS.forEach((k) => next.delete(k));
        if (patch.filterKey) {
          if (patch.filterValue) next.set(patch.filterKey, patch.filterValue);
          else next.delete(patch.filterKey);
        }
        if (patch.q !== undefined) {
          if (patch.q) next.set("q", patch.q);
          else next.delete("q");
        }
        if (patch.sort !== undefined) {
          if (patch.sort !== DEFAULT_SORT) next.set("sort", patch.sort);
          else next.delete("sort");
        }
        if (patch.page !== undefined) {
          if (patch.page > 1) next.set("page", String(patch.page));
          else next.delete("page");
        }
      });
    },
    [writeUrl],
  );

  const openDossier = useCallback((id: string) => writeUrl((n) => n.set("dossie", id)), [writeUrl]);
  const closeDossier = useCallback(() => writeUrl((n) => n.delete("dossie")), [writeUrl]);

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader
        title="Empresas"
        description="Base de prospecção. Ordene por score, filtre e abra o dossiê de uma empresa para decidir a abordagem."
        actions={
          <>
            <div className="hidden w-[360px] xl:block">
              <IndividualSearch variant="page" />
            </div>
            <Link href="/importar" className="inline-flex h-8 items-center gap-2 rounded-md border border-gray-300 bg-white px-3 text-[13px] font-medium text-gray-900 hover:bg-gray-50">
              <Upload className="size-3.5" aria-hidden="true" /> Importar
            </Link>
            <Link href="/empresas/nova" className="inline-flex h-8 items-center gap-2 rounded-md bg-v4-red-dark px-3 text-[13px] font-medium text-white hover:bg-v4-red-deeper">
              <UserPlus className="size-3.5" aria-hidden="true" /> Cadastrar
            </Link>
          </>
        }
      />
      <CompaniesTable params={params} onParams={onParams} onOpen={openDossier} />

      <Sheet open={!!dossieId} onClose={closeDossier} title="Dossiê da empresa" description="Leitura rápida no topo. Abas para diagnóstico, demanda, cases e evidências." width={880}>
        {dossieId && <DossierView key={dossieId} companyId={dossieId} onOpenPage={closeDossier} />}
      </Sheet>
    </div>
  );
}
