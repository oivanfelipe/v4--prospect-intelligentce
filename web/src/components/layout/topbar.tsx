"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import { LogOut, Menu as MenuIcon, UserRound } from "lucide-react";
import { api } from "@/lib/api";
import { roleLabel } from "@/lib/labels";
import type { User } from "@/lib/types";
import { IndividualSearch } from "@/components/companies/individual-search";
import { Menu } from "@/components/ui/popover";
import { Button } from "@/components/ui/button";
import { Sheet } from "@/components/ui/overlay";
import { SidebarContent } from "./sidebar";

export function Topbar({ user }: { user: User }) {
  const router = useRouter();
  const [drawer, setDrawer] = useState(false);

  const logout = useMutation({
    mutationFn: () => api<void>("/auth/logout", { method: "POST", silent: true }),
    onSettled: () => router.replace("/login"),
  });

  return (
    <header className="sticky top-0 z-20 flex h-[var(--topbar-h)] items-center gap-3 border-b border-gray-200 bg-white px-4 lg:px-6">
      <Button variant="ghost" size="icon" className="lg:hidden" aria-label="Abrir menu de navegação" onClick={() => setDrawer(true)}>
        <MenuIcon className="size-4" aria-hidden="true" />
      </Button>
      <div className="ml-auto flex min-w-0 flex-1 items-center justify-end gap-3">
        <div className="hidden w-full max-w-[420px] md:block">
          <IndividualSearch />
        </div>
        <Menu
          label="Menu do usuário"
          trigger={
            <span className="inline-flex h-8 items-center gap-2 rounded-md border border-gray-200 px-2.5 text-[13px] text-gray-900 hover:bg-gray-50">
              <UserRound className="size-4 text-gray-700" aria-hidden="true" />
              <span className="hidden max-w-[160px] truncate sm:inline">{user.name}</span>
              <span className="hidden text-[12px] text-gray-700 xl:inline">· {roleLabel[user.role]}</span>
            </span>
          }
          items={[
            { label: "Sair", icon: <LogOut className="size-4" />, onSelect: () => logout.mutate(), danger: true },
          ]}
        />
      </div>
      <Sheet open={drawer} onClose={() => setDrawer(false)} title="Navegação" side="left" width={260}>
        <div className="h-full bg-graphite">
          <SidebarContent isAdmin={user.role === "admin"} onNavigate={() => setDrawer(false)} />
        </div>
      </Sheet>
    </header>
  );
}
