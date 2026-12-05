"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { User } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";

const schema = z.object({
  email: z.string().trim().email("Informe um e-mail válido."),
  password: z.string().min(1, "Informe a senha."),
});
type Values = z.infer<typeof schema>;

export function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next");
  const {
    register,
    handleSubmit,
    formState: { errors },
    setError,
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { email: "", password: "" } });

  const login = useMutation({
    mutationFn: (v: Values) => api<User>("/auth/login", { method: "POST", body: v, silent: true }),
    onSuccess: () => {
      router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/empresas");
      router.refresh();
    },
    onError: (err: Error & { detail?: unknown }) => {
      setError("password", { message: typeof err.detail === "string" ? err.detail : "Não foi possível entrar." });
    },
  });

  return (
    <form className="space-y-4" onSubmit={handleSubmit((v) => login.mutate(v))} noValidate>
      <Field label="E-mail" required error={errors.email?.message}>
        {(id) => <Input id={id} type="email" autoComplete="username" autoFocus {...register("email")} aria-invalid={!!errors.email} />}
      </Field>
      <Field label="Senha" required error={errors.password?.message}>
        {(id) => <Input id={id} type="password" autoComplete="current-password" {...register("password")} aria-invalid={!!errors.password} />}
      </Field>
      <Button type="submit" variant="primary" className="h-9 w-full" loading={login.isPending}>
        Entrar
      </Button>
    </form>
  );
}
