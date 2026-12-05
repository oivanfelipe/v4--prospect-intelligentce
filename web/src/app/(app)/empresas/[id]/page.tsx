"use client";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ChevronLeft } from "lucide-react";
import { DossierView } from "@/components/companies/dossier/dossier-view";

export default function DossiePage() {
  const { id } = useParams<{ id: string }>();
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="border-b border-gray-200 px-6 py-3">
        <Link href="/empresas" className="inline-flex items-center gap-1 text-[13px] text-gray-700 hover:text-gray-900">
          <ChevronLeft className="size-3.5" aria-hidden="true" />
          Voltar para empresas
        </Link>
      </div>
      <div className="mx-auto w-full max-w-[1100px] flex-1">
        <DossierView companyId={id} />
      </div>
    </div>
  );
}
