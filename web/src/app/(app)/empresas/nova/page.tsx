"use client";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/ui/page-header";
import { IndividualSearch } from "@/components/companies/individual-search";
import { CompanyForm } from "@/components/companies/company-form";
import { parseQuickInput } from "@/lib/company-input";

function NovaInner() {
  const sp = useSearchParams();
  const q = sp.get("q") ?? "";
  return (
    <div className="mx-auto w-full max-w-[1100px] space-y-7 p-6">
      <section aria-labelledby="pesquisa-titulo" className="space-y-2">
        <h2 id="pesquisa-titulo" className="text-[14px] font-semibold text-gray-900">
          1. Pesquise antes de cadastrar
        </h2>
        <p className="text-[13px] text-gray-700">Nome, site, CNPJ, telefone ou cidade. Se a empresa já existe, abrimos o dossiê.</p>
        <IndividualSearch variant="page" />
      </section>
      <section aria-labelledby="cadastro-titulo" className="space-y-4">
        <h2 id="cadastro-titulo" className="text-[14px] font-semibold text-gray-900">
          2. Cadastro individual
        </h2>
        <CompanyForm key={q} initial={q ? parseQuickInput(q) : {}} />
      </section>
    </div>
  );
}

export default function NovaEmpresaPage() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Cadastrar empresa" description="Indicação, networking, evento ou pesquisa manual. A descoberta roda em segundo plano." />
      <Suspense fallback={null}>
        <NovaInner />
      </Suspense>
    </div>
  );
}
