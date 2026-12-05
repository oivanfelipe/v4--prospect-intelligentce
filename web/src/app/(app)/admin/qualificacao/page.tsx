import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { QualificationAdmin } from "@/components/admin/qualification";

export const metadata: Metadata = { title: "Qualificação" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Qualificação e score" description="Elegibilidade, pesos, bandas de prioridade e referências de ticket por segmento." />
      <QualificationAdmin />
    </div>
  );
}
