"use client";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search, UserCog } from "lucide-react";
import { api } from "@/lib/api";
import type { AuditEntry, User } from "@/lib/types";
import { formatDateTime } from "@/lib/format";
import { roleLabel } from "@/lib/labels";
import { useCurrentUser } from "@/components/layout/auth-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/overlay";
import { Field, Input, Select } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";

const userSchema = z.object({
  name: z.string().trim().min(2, "Informe o nome."),
  email: z.string().trim().email("E-mail inválido."),
  password: z.string().min(10, "Use ao menos 10 caracteres."),
  role: z.enum(["admin", "operador"]),
  can_import: z.boolean(),
});
type UserValues = z.infer<typeof userSchema>;

export function UsersAdmin() {
  const me = useCurrentUser();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "users"], queryFn: () => api<User[]>("/admin/users") });
  const [open, setOpen] = useState(false);
  const [toggle, setToggle] = useState<User | null>(null);

  const patch = useMutation({
    mutationFn: (u: User) => api(`/admin/users/${u.id}`, { method: "PATCH", body: { is_active: !u.is_active } }),
    onSuccess: () => {
      setToggle(null);
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
    },
  });

  const form = useForm<UserValues>({ resolver: zodResolver(userSchema), defaultValues: { name: "", email: "", password: "", role: "operador", can_import: true } });
  const create = useMutation({
    mutationFn: (v: UserValues) => api("/admin/users", { method: "POST", body: v }),
    onSuccess: () => {
      setOpen(false);
      form.reset();
      qc.invalidateQueries({ queryKey: ["admin", "users"] });
    },
  });

  return (
    <div className="space-y-7 p-6">
      <Section
        title="Usuários"
        description="Operadores qualificam e consultam. Administradores também configuram regras, integrações e usuários."
        actions={
          <Button variant="primary" size="sm" onClick={() => setOpen(true)}>
            <Plus className="size-3.5" aria-hidden="true" /> Novo usuário
          </Button>
        }
      >
        {q.isPending ? (
          <BlockSkeleton lines={4} />
        ) : q.isError ? (
          <EmptyState title="Não foi possível carregar os usuários" action={<Button onClick={() => q.refetch()}>Tentar novamente</Button>} />
        ) : (
          <TableWrap className="rounded-md border border-gray-200">
            <DataTable aria-label="Usuários">
              <THead>
                <tr>
                  <TH>Nome</TH>
                  <TH>E-mail</TH>
                  <TH>Perfil</TH>
                  <TH>Pode importar</TH>
                  <TH>Situação</TH>
                  <TH><span className="sr-only">Ações</span></TH>
                </tr>
              </THead>
              <tbody>
                {(q.data ?? []).map((u) => (
                  <TR key={u.id}>
                    <TD className="font-medium">
                      {u.name}
                      {u.id === me.id && <span className="ml-2 text-[12px] text-muted">(você)</span>}
                    </TD>
                    <TD className="text-gray-800">{u.email}</TD>
                    <TD>{roleLabel[u.role]}</TD>
                    <TD>{u.can_import ? "Sim" : "Não"}</TD>
                    <TD>{u.is_active ? <Badge tone="success">Ativo</Badge> : <Badge tone="neutral">Desativado</Badge>}</TD>
                    <TD className="text-right">
                      <Button variant="ghost" size="sm" disabled={u.id === me.id} onClick={() => setToggle(u)} aria-label={`${u.is_active ? "Desativar" : "Ativar"} ${u.name}`}>
                        <UserCog className="size-3.5" aria-hidden="true" />
                        {u.is_active ? "Desativar" : "Ativar"}
                      </Button>
                    </TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        )}
      </Section>

      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Novo usuário"
        footer={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)}>Cancelar</Button>
            <Button variant="primary" loading={create.isPending} onClick={form.handleSubmit((v) => create.mutate(v))}>Criar usuário</Button>
          </>
        }
      >
        <form className="grid gap-3 sm:grid-cols-2" noValidate>
          <Field label="Nome" required error={form.formState.errors.name?.message}>
            {(id) => <Input id={id} {...form.register("name")} />}
          </Field>
          <Field label="E-mail" required error={form.formState.errors.email?.message}>
            {(id) => <Input id={id} type="email" {...form.register("email")} />}
          </Field>
          <Field label="Senha inicial" required hint="Mínimo de 10 caracteres." error={form.formState.errors.password?.message}>
            {(id) => <Input id={id} type="password" autoComplete="new-password" {...form.register("password")} />}
          </Field>
          <Field label="Perfil" required>
            {(id) => <Select id={id} {...form.register("role")} options={[{ value: "operador", label: "Operador" }, { value: "admin", label: "Administrador" }]} />}
          </Field>
          <label className="flex items-center gap-2 text-[13px] sm:col-span-2">
            <Checkbox {...form.register("can_import")} />
            Pode importar planilhas
          </label>
        </form>
      </Dialog>

      <ConfirmDialog
        open={!!toggle}
        onClose={() => setToggle(null)}
        onConfirm={() => toggle && patch.mutate(toggle)}
        loading={patch.isPending}
        danger={!!toggle?.is_active}
        title={toggle?.is_active ? "Desativar usuário?" : "Reativar usuário?"}
        confirmLabel={toggle?.is_active ? "Desativar" : "Reativar"}
        description={
          toggle?.is_active ? (
            <>
              <span className="font-medium">{toggle.name}</span> perde o acesso imediatamente. O histórico é mantido.
            </>
          ) : (
            <>
              <span className="font-medium">{toggle?.name}</span> volta a acessar com o perfil atual.
            </>
          )
        }
      />
    </div>
  );
}

function detailsText(d: AuditEntry["details"]): string {
  if (!d) return "";
  return Object.entries(d)
    .map(([k, v]) => `${k}: ${typeof v === "object" && v !== null ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

const ACTIONS = ["todas", "company.create", "company.priority", "company.enrich", "manual_info.create", "knowledge.update", "case.sync", "settings.update", "user.create", "user.update", "api_credential.create", "api_credential.revoke", "lab.review", "rule.update"];

export function AuditAdmin() {
  const [action, setAction] = useState("todas");
  const [limit, setLimit] = useState(100);
  const q = useQuery({
    queryKey: ["admin", "audit", action, limit],
    queryFn: () => api<AuditEntry[]>("/admin/audit", { query: { action: action === "todas" ? undefined : action, limit } }),
  });
  return (
    <div className="space-y-6 p-6">
      <Section title="Auditoria" description="Registro de escritas relevantes: quem, quando e o quê. Somente leitura.">
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <Field label="Ação">
            {(id) => <Select id={id} value={action} onChange={(e) => setAction(e.target.value)} className="w-64" options={ACTIONS.map((a) => ({ value: a, label: a === "todas" ? "Todas as ações" : a }))} />}
          </Field>
          <Field label="Quantidade">
            {(id) => <Select id={id} value={String(limit)} onChange={(e) => setLimit(Number(e.target.value))} className="w-32" options={[50, 100, 300].map((n) => ({ value: String(n), label: `${n} registros` }))} />}
          </Field>
          <Button variant="secondary" size="md" onClick={() => q.refetch()} className="mb-px">
            <Search className="size-3.5" aria-hidden="true" /> Atualizar
          </Button>
        </div>
        {q.isPending ? (
          <BlockSkeleton lines={8} />
        ) : (q.data ?? []).length === 0 ? (
          <EmptyState title="Nenhum registro para este filtro" />
        ) : (
          <TableWrap maxHeight="560px" className="rounded-md border border-gray-200">
            <DataTable aria-label="Registros de auditoria">
              <THead>
                <tr>
                  <TH>Quando</TH>
                  <TH>Quem</TH>
                  <TH>Ação</TH>
                  <TH>Alvo</TH>
                  <TH>Detalhes</TH>
                </tr>
              </THead>
              <tbody>
                {q.data!.map((e) => (
                  <TR key={e.id}>
                    <TD className="whitespace-nowrap text-gray-700">{formatDateTime(e.at)}</TD>
                    <TD>{e.actor_type}{e.actor_id ? ` · ${e.actor_id}` : ""}</TD>
                    <TD className="font-mono text-[12.5px]">{e.action}</TD>
                    <TD className="max-w-[200px] truncate text-gray-800">{[e.entity, e.entity_id].filter(Boolean).join(" #") || "—"}</TD>
                    <TD className="max-w-[420px] truncate text-[12.5px] text-gray-700" title={detailsText(e.details)}>{detailsText(e.details) || "—"}</TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        )}
      </Section>
    </div>
  );
}
