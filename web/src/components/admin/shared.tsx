"use client";
import { useQuery } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { api } from "@/lib/api";
import type { SettingsMap } from "@/lib/types";
import { useIsAdmin } from "@/components/layout/auth-context";
import { EmptyState } from "@/components/ui/empty-state";

/** Só administradores veem o conteúdo; operadores recebem aviso (a rota também é bloqueada na API). */
export function AdminGuard({ children }: { children: ReactNode }) {
  const isAdmin = useIsAdmin();
  if (!isAdmin) {
    return (
      <EmptyState
        icon={<ShieldAlert />}
        title="Acesso restrito a administradores"
        description={
          <>
            Esta área exige perfil de administrador. <Link href="/empresas" className="underline">Voltar para empresas</Link>.
          </>
        }
      />
    );
  }
  return <>{children}</>;
}

/** Configurações administráveis: GET /api/settings devolve o mapa plano {chave: valor}. */
export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: () => api<SettingsMap>("/settings"),
  });
}

export const num = (v: unknown, fallback = 0): number => (typeof v === "number" ? v : Number(v ?? fallback) || fallback);
