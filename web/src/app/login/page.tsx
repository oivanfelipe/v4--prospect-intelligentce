import type { Metadata } from "next";
import { Suspense } from "react";
import { LoginForm } from "@/components/auth/login-form";

export const metadata: Metadata = { title: "Entrar" };

export default function LoginPage() {
  return (
    <main className="grid min-h-dvh lg:grid-cols-[minmax(0,1fr)_minmax(420px,520px)]">
      <aside className="flex flex-col justify-between bg-graphite p-10 text-white">
        <p className="text-[20px] font-bold tracking-tight">
          <span className="text-v4-red">V4</span> · Sales Intelligence
        </p>
        <div className="max-w-md space-y-3">
          <p className="text-[22px] leading-8 font-semibold">Saiba quem prospectar antes de falar com a empresa.</p>
          <p className="text-[14px] leading-6 text-neutral-300">
            Elegibilidade, ticket, maturidade digital e cases compatíveis num dossiê de leitura rápida. Cada informação traz fonte, método e confiança.
          </p>
        </div>
        <p className="text-[12px] text-neutral-400">Uso interno da equipe comercial V4 Company.</p>
      </aside>
      <section className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <h1 className="text-[20px] font-semibold text-gray-900">Entrar</h1>
          <p className="mt-1 mb-6 text-[13px] text-gray-700">Use seu e-mail corporativo e senha.</p>
          <Suspense fallback={null}>
            <LoginForm />
          </Suspense>
        </div>
      </section>
    </main>
  );
}
