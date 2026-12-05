import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { LabAdmin } from "@/components/admin/lab";

export const metadata: Metadata = { title: "Laboratório" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Laboratório de qualidade" description="Avalie amostras de relatórios, acompanhe a evolução e aprove regras estratégicas." />
      <LabAdmin />
    </div>
  );
}
