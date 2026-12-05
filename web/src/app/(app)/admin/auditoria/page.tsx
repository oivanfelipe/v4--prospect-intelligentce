import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { AuditAdmin } from "@/components/admin/users-audit";

export const metadata: Metadata = { title: "Auditoria" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Auditoria" description="Registro de quem fez o quê e quando." />
      <AuditAdmin />
    </div>
  );
}
