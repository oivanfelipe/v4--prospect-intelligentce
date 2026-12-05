"use client";
import type { ReactNode } from "react";
import { useMe } from "@/lib/queries";
import { AppShell } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";

export default function AppLayout({ children }: { children: ReactNode }) {
  const me = useMe();

  if (me.isPending) {
    return (
      <div role="status" aria-label="Carregando aplicação" className="flex min-h-dvh items-stretch">
        <div className="hidden w-[var(--sidebar-w)] bg-graphite lg:block" />
        <div className="flex-1 space-y-3 p-6">
          <Skeleton className="h-8 w-64" />
          <Skeleton className="h-4 w-96" />
        </div>
      </div>
    );
  }

  if (me.isError || !me.data) {
    // 401 já redireciona para /login; aqui é falha de rede ou do servidor.
    return (
      <EmptyState
        className="min-h-dvh"
        title="Não foi possível carregar sua sessão"
        description="O servidor não respondeu. Verifique se a API está em execução."
        action={
          <Button variant="secondary" onClick={() => me.refetch()}>
            Tentar novamente
          </Button>
        }
      />
    );
  }

  return <AppShell user={me.data}>{children}</AppShell>;
}
