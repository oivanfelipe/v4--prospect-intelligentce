"use client";
import type { ReactNode } from "react";
import type { User } from "@/lib/types";
import { AuthProvider } from "./auth-context";
import { Sidebar } from "./sidebar";
import { Topbar } from "./topbar";
import { DiscoveryProvider } from "@/components/companies/discovery-panel";

export function AppShell({ user, children }: { user: User; children: ReactNode }) {
  return (
    <AuthProvider value={user}>
      <DiscoveryProvider>
        <div className="min-h-dvh bg-white">
          <Sidebar isAdmin={user.role === "admin"} />
          <div className="flex min-h-dvh flex-col lg:pl-[var(--sidebar-w)]">
            <Topbar user={user} />
            <main id="conteudo" className="flex min-w-0 flex-1 flex-col">
              {children}
            </main>
          </div>
        </div>
      </DiscoveryProvider>
    </AuthProvider>
  );
}
