import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { KnowledgeAdmin } from "@/components/admin/knowledge";

export const metadata: Metadata = { title: "Conhecimento" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Conhecimento" description="Documentos, instruções globais e busca de teste usados pela inteligência comercial." />
      <KnowledgeAdmin />
    </div>
  );
}
