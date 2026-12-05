import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { CasesAdmin } from "@/components/admin/cases";

export const metadata: Metadata = { title: "Cases" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Cases de sucesso" description="Validação, autorização e indicadores dos cases usados nas propostas." />
      <CasesAdmin />
    </div>
  );
}
