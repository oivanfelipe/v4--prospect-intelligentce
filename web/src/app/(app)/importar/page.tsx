import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { ImportWizard } from "@/components/imports/import-wizard";

export const metadata: Metadata = { title: "Importar planilha" };

export default function ImportarPage() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Importar planilha" description="Envie indicações e listas de empresas. Cada lote fica registrado com origem e resultado." />
      <div className="mx-auto w-full max-w-[1100px] p-6">
        <ImportWizard />
      </div>
    </div>
  );
}
