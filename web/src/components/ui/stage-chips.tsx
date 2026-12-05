import { Check, CircleDashed, Minus, X, Ban } from "lucide-react";
import type { InfoStage, StageState } from "@/lib/types";
import { infoStageLabel, stageStateLabel } from "@/lib/labels";
import { Tooltip } from "./tooltip";
import { cn } from "@/lib/utils";

export const INFO_STAGES: InfoStage[] = ["cnpj", "site", "tags", "demanda", "noticias", "vagas", "cases", "manual"];

const stateStyle: Record<StageState, { cls: string; Icon: typeof Check; msg: string }> = {
  concluida: { cls: "border-success-line bg-success-soft text-success-ink", Icon: Check, msg: "Concluída" },
  pendente: { cls: "border-gray-300 bg-white text-gray-600", Icon: CircleDashed, msg: "Pendente: ainda não processada" },
  falha: { cls: "border-danger-line bg-danger-soft text-danger-ink", Icon: X, msg: "Falha: será reprocessada automaticamente ou pode ser reenfileirada" },
  ignorada: { cls: "border-neutral-line bg-neutral-soft text-neutral-ink", Icon: Minus, msg: "Ignorada: não se aplica a esta empresa (ex.: sem site)" },
  indisponivel: { cls: "border-neutral-line bg-white text-neutral-ink border-dashed", Icon: Ban, msg: "Indisponível: integração desligada ou sem credencial" },
};

/** Chips compactos de etapas de informação. `states` vem de stage_states; `hasManual` marca a etapa manual. */
export function StageChips({
  states,
  hasManual,
  className,
}: {
  states: Partial<Record<InfoStage, StageState>>;
  hasManual?: boolean;
  className?: string;
}) {
  return (
    <ul className={cn("flex flex-wrap items-center gap-1", className)} aria-label="Etapas de informação">
      {INFO_STAGES.map((stage) => {
        const state: StageState =
          stage === "manual" ? (hasManual ? "concluida" : "pendente") : (states[stage] ?? "pendente");
        const s = stateStyle[state];
        return (
          <li key={stage}>
            <Tooltip content={`${infoStageLabel[stage]}: ${stageStateLabel[state]}. ${s.msg}`}>
              <span
                className={cn(
                  "inline-flex h-[18px] items-center gap-1 rounded-sm border px-1 text-[11px] leading-none font-medium",
                  s.cls,
                )}
              >
                <s.Icon className="size-2.5" aria-hidden="true" />
                {infoStageLabel[stage]}
                <span className="sr-only">{stageStateLabel[state]}</span>
              </span>
            </Tooltip>
          </li>
        );
      })}
    </ul>
  );
}
