import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { IntegrationsAdmin } from "@/components/admin/integrations";

export const metadata: Metadata = { title: "Integrações" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Integrações e credenciais" description="Estado dos provedores externos e chaves da API para agentes." />
      <IntegrationsAdmin />
    </div>
  );
}
