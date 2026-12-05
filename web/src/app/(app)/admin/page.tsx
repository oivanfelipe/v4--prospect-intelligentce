import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { AdminDashboard } from "@/components/admin/dashboard";

export const metadata: Metadata = { title: "Visão geral" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Visão geral" description="Entradas, prioridades, consumo de IA e falhas do dia." />
      <AdminDashboard />
    </div>
  );
}
