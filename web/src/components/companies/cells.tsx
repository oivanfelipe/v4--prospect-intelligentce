import type { CompanyRow, FinancialStatus, ProcessingStatus, TicketPotential } from "@/lib/types";
import { financialStatusLabel, processingStatusLabel, ticketLabel } from "@/lib/labels";
import { formatCnpj, hostOf } from "@/lib/format";
import { Badge, StatusDot, type Tone } from "@/components/ui/badge";
import type { StatusTone } from "@/components/ui/badge";

/** Elegibilidade: confirmado = verde sólido; provável = verde contorno; indeterminado = cinza; risco = âmbar/vermelho. */
const eligibilityTone: Record<FinancialStatus, Tone> = {
  elegivel_confirmado: "success",
  provavelmente_elegivel: "success-outline",
  indeterminado: "neutral",
  provavelmente_inelegivel: "warning",
  inelegivel_confirmado: "danger",
};

export function EligibilityBadge({ status }: { status: FinancialStatus }) {
  return <Badge tone={eligibilityTone[status]}>{financialStatusLabel[status]}</Badge>;
}

export function TicketText({ value }: { value: TicketPotential }) {
  const label = ticketLabel[value];
  const strong = value === "muito_alto" || value === "alto";
  return <span className={strong ? "font-medium text-gray-900" : "text-gray-800"}>{label}</span>;
}

const statusTone: Record<ProcessingStatus, StatusTone> = {
  pronta: "success",
  processando: "info",
  em_fila: "info",
  reprocessamento: "info",
  normalizada: "neutral",
  importada: "neutral",
  identificacao_pendente: "neutral",
  aguardando_cota: "warning",
  analise_parcial: "warning",
  em_revisao: "warning",
  reprovada: "danger",
  falha_recuperavel: "danger",
  falha_definitiva: "danger",
};

export function ProcessingStatusDot({ status }: { status: ProcessingStatus }) {
  return <StatusDot tone={statusTone[status]} label={processingStatusLabel[status]} />;
}

export function NameCell({ company }: { company: Pick<CompanyRow, "name" | "domain" | "legal_name"> }) {
  return (
    <div className="flex min-w-0 flex-col leading-tight">
      <span className="truncate font-medium text-gray-900" title={company.name}>
        {company.name}
      </span>
      <span className="truncate text-[12px] text-muted" title={company.legal_name ?? undefined}>
        {hostOf(company.domain) ?? "sem site"}
      </span>
    </div>
  );
}

export function CnpjText({ value }: { value: string | null }) {
  return <span className="font-mono text-[12.5px] text-gray-800 tabular-nums">{value ? formatCnpj(value) : "—"}</span>;
}
