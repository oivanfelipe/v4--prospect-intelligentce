"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, Plus, Ban } from "lucide-react";
import { api } from "@/lib/api";
import type { ApiCredential, CreatedCredential, IntegrationStatus, LimiterState, ProcessingUsage, UsageRow } from "@/lib/types";
import { formatDateTime, formatInt } from "@/lib/format";
import { Badge, StatusDot, type StatusTone } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/overlay";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Field, Input } from "@/components/ui/input";
import { Section } from "@/components/ui/page-header";
import { EmptyState } from "@/components/ui/empty-state";
import { BlockSkeleton } from "@/components/ui/skeleton";
import { TableWrap, DataTable, THead, TH, TR, TD } from "@/components/ui/table";
import { copyText } from "@/components/companies/dossier/copy-button";

const SCOPES = [
  { value: "companies:read", label: "Empresas (leitura)" },
  { value: "companies:write", label: "Empresas (escrita)" },
  { value: "intelligence:read", label: "Contexto e inteligência (leitura)" },
  { value: "enrichment:write", label: "Iniciar enriquecimento" },
  { value: "jobs:read", label: "Status de jobs" },
];

const stateTone: Record<IntegrationStatus["state"], StatusTone> = {
  ativa: "success",
  sem_dados: "neutral",
  sem_credencial: "warning",
  com_erro: "danger",
  desligada: "neutral",
};
const stateLabel: Record<IntegrationStatus["state"], string> = {
  ativa: "Ativa",
  sem_dados: "Sem uso registrado",
  sem_credencial: "Sem credencial",
  com_erro: "Com erro",
  desligada: "Desligada",
};

/** Provedores externos com o prefixo usado em `provedor` (consumo) e `key` (limitador). */
const PROVIDERS: { id: string; name: string; description: string; match: string }[] = [
  { id: "groq", name: "Groq (IA)", description: "Inteligência comercial e sugestões do laboratório.", match: "groq" },
  { id: "brasilapi", name: "BrasilAPI", description: "Consulta de CNPJ (cadastro público).", match: "brasilapi" },
  { id: "google_ads", name: "Google Ads", description: "Volume de busca e faixa de CPC para demanda.", match: "google_ads" },
  { id: "pagespeed", name: "PageSpeed", description: "Desempenho mobile do site (nota 0–100).", match: "pagespeed" },
  { id: "google_sheets", name: "Google Sheets", description: "Sincronização dos cases e dos argumentos.", match: "google_sheets" },
];

function deriveStatus(p: (typeof PROVIDERS)[number], consumo: UsageRow[], limiters: LimiterState[], dias: number): IntegrationStatus {
  const rows = consumo.filter((r) => r.provedor.startsWith(p.match));
  const lims = limiters.filter((l) => l.key.startsWith(p.match));
  const blocked = lims.find((l) => l.blocked_until);
  const calls = rows.reduce((acc, r) => acc + r.chamadas, 0);
  const last = rows.map((r) => r.dia).sort().at(-1) ?? null;
  let state: IntegrationStatus["state"] = "sem_dados";
  let detail = `Nenhuma chamada nos últimos ${dias} dias.`;
  if (blocked) {
    state = "com_erro";
    detail = `Limitado por taxa até ${formatDateTime(blocked.blocked_until)}.`;
  } else if (calls > 0) {
    state = "ativa";
    detail = `${formatInt(calls)} chamadas nos últimos ${dias} dias.`;
  }
  return { id: p.id, name: p.name, description: p.description, state, detail, last_success_at: last };
}

/** Estado de cada provedor derivado do uso real (/api/processing/usage). Segredos nunca são exibidos. */
export function IntegrationsAdmin() {
  const usage = useQuery({ queryKey: ["processing", "usage"], queryFn: () => api<ProcessingUsage>("/processing/usage") });
  const consumo = usage.data?.consumo ?? [];
  const limiters = usage.data?.limiters ?? [];
  const dias = usage.data?.periodo_dias ?? 14;
  const items = PROVIDERS.map((p) => deriveStatus(p, consumo, limiters, dias));

  return (
    <div className="space-y-7 p-6">
      <Section title="Provedores" description="Status derivado do uso real dos últimos dias. Não exibimos segredos.">
        {usage.isPending ? (
          <BlockSkeleton lines={5} />
        ) : usage.isError ? (
          <EmptyState title="Não foi possível carregar o uso dos provedores" action={<Button onClick={() => usage.refetch()}>Tentar novamente</Button>} />
        ) : (
          <TableWrap className="rounded-md border border-gray-200">
            <DataTable aria-label="Status das integrações">
              <THead>
                <tr>
                  <TH>Integração</TH>
                  <TH>Estado</TH>
                  <TH>Último uso</TH>
                  <TH>Observação</TH>
                </tr>
              </THead>
              <tbody>
                {items.map((i) => (
                  <TR key={i.id}>
                    <TD>
                      <p className="font-medium">{i.name}</p>
                      <p className="text-[12.5px] text-gray-700">{i.description}</p>
                    </TD>
                    <TD>
                      <StatusDot tone={stateTone[i.state]} label={stateLabel[i.state]} />
                    </TD>
                    <TD className="whitespace-nowrap text-[12.5px] text-gray-700">{i.last_success_at ?? "—"}</TD>
                    <TD className="text-[12.5px] text-gray-700">{i.detail}</TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        )}
      </Section>
      <ApiCredentials />
    </div>
  );
}

function ApiCredentials() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["api-credentials"], queryFn: () => api<ApiCredential[]>("/admin/api-credentials") });
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<CreatedCredential | null>(null);
  const [revoking, setRevoking] = useState<ApiCredential | null>(null);
  const [name, setName] = useState("");
  const [scopes, setScopes] = useState<string[]>(["companies:read", "intelligence:read"]);

  const create = useMutation({
    mutationFn: () => api<CreatedCredential>("/admin/api-credentials", { method: "POST", body: { name, scopes } }),
    onSuccess: (res) => {
      setCreating(false);
      setCreated(res);
      setName("");
      qc.invalidateQueries({ queryKey: ["api-credentials"] });
    },
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/admin/api-credentials/${id}/revoke`, { method: "POST" }),
    onSuccess: () => {
      setRevoking(null);
      qc.invalidateQueries({ queryKey: ["api-credentials"] });
    },
  });

  return (
    <Section
      title="Credenciais de agentes externos"
      description="Chaves para a API v1 (X-API-Key). Cada chave tem escopos mínimos; revogue quando não usar."
      actions={
        <Button variant="primary" size="sm" onClick={() => setCreating(true)}>
          <Plus className="size-3.5" aria-hidden="true" /> Nova credencial
        </Button>
      }
    >
      {q.isPending ? (
        <BlockSkeleton lines={3} />
      ) : (q.data ?? []).length === 0 ? (
        <EmptyState icon={<KeyRound />} title="Nenhuma credencial criada" description="Crie uma para um agente externo consumir o contexto das empresas." />
      ) : (
        <TableWrap className="rounded-md border border-gray-200">
          <DataTable aria-label="Credenciais de API">
            <THead>
              <tr>
                <TH>Nome</TH>
                <TH>Prefixo</TH>
                <TH>Escopos</TH>
                <TH>Criada em</TH>
                <TH>Último uso</TH>
                <TH>Situação</TH>
                <TH />
              </tr>
            </THead>
            <tbody>
              {q.data!.map((c) => (
                <TR key={c.id}>
                  <TD className="font-medium">{c.name}</TD>
                  <TD className="font-mono text-[12.5px]">{c.key_prefix}…</TD>
                  <TD className="text-[12.5px] text-gray-800">{c.scopes.join(", ")}</TD>
                  <TD className="whitespace-nowrap">{formatDateTime(c.created_at)}</TD>
                  <TD className="whitespace-nowrap">{formatDateTime(c.last_used_at)}</TD>
                  <TD>{c.revoked_at || !c.is_active ? <Badge tone="danger">Revogada</Badge> : <Badge tone="success">Ativa</Badge>}</TD>
                  <TD className="text-right">
                    {!c.revoked_at && c.is_active && (
                      <Button variant="ghost" size="sm" onClick={() => setRevoking(c)}>
                        <Ban className="size-3.5" aria-hidden="true" /> Revogar
                      </Button>
                    )}
                  </TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}

      <Dialog
        open={creating}
        onClose={() => setCreating(false)}
        title="Nova credencial de API"
        description="A chave é exibida uma única vez, logo após a criação."
        footer={
          <>
            <Button variant="secondary" onClick={() => setCreating(false)}>Cancelar</Button>
            <Button variant="primary" disabled={name.trim().length < 3 || scopes.length === 0} loading={create.isPending} onClick={() => create.mutate()}>
              Criar credencial
            </Button>
          </>
        }
      >
        <div className="space-y-4">
          <Field label="Nome do agente" required hint="Ex.: Agente de prospecção Lisboa.">
            {(id) => <Input id={id} value={name} onChange={(e) => setName(e.target.value)} />}
          </Field>
          <fieldset>
            <legend className="mb-2 text-[12.5px] font-medium text-gray-700">Escopos</legend>
            <div className="space-y-2">
              {SCOPES.map((sc) => (
                <label key={sc.value} className="flex items-center gap-2 text-[13px]">
                  <Checkbox
                    checked={scopes.includes(sc.value)}
                    onChange={(e) => setScopes((prev) => (e.target.checked ? [...prev, sc.value] : prev.filter((x) => x !== sc.value)))}
                  />
                  {sc.label} <span className="font-mono text-[12px] text-muted">{sc.value}</span>
                </label>
              ))}
            </div>
          </fieldset>
        </div>
      </Dialog>

      <Dialog
        open={!!created}
        onClose={() => setCreated(null)}
        title="Copie a chave agora"
        description="Por segurança ela não será mostrada de novo. Guarde-a no cofre de segredos do agente."
        footer={
          <>
            <Button variant="secondary" onClick={() => created && copyText(created.api_key, "Chave copiada.")}>
              <Copy className="size-3.5" aria-hidden="true" /> Copiar chave
            </Button>
            <Button variant="primary" onClick={() => setCreated(null)}>Já copiei</Button>
          </>
        }
      >
        <code className="block rounded-md bg-gray-900 p-3 font-mono text-[13px] break-all text-white select-all" aria-label="Chave de API">
          {created?.api_key}
        </code>
      </Dialog>

      <ConfirmDialog
        open={!!revoking}
        onClose={() => setRevoking(null)}
        onConfirm={() => revoking && revoke.mutate(revoking.id)}
        loading={revoke.isPending}
        danger
        title="Revogar esta credencial?"
        confirmLabel="Revogar"
        description={<>O agente <span className="font-medium">{revoking?.name}</span> deixará de acessar a API imediatamente. Esta ação não pode ser desfeita.</>}
      />
    </Section>
  );
}

