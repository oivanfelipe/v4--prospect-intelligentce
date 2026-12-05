import type { Metadata } from "next";
import { PageHeader } from "@/components/ui/page-header";
import { UsersAdmin } from "@/components/admin/users-audit";

export const metadata: Metadata = { title: "Usuários" };

export default function Page() {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader title="Usuários" description="Quem acessa a plataforma e com qual perfil." />
      <UsersAdmin />
    </div>
  );
}
