import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { ProcessingAdmin } from "@/components/admin/processing";

export const metadata: Metadata = { title: "Processamento" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Processamento" description="Fila de tarefas, limites de IA e consumo por provedor." />
      <ProcessingAdmin />
    </div>
  );
}
