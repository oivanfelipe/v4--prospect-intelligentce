/** Mapeia as etapas do pipeline (stage_states do backend) para os chips de informação da interface. */
import type { CompanyRow, InfoStage, Stage, StageState } from "./types";

const INFO_TO_STAGE: Record<Exclude<InfoStage, "manual">, Stage> = {
  cnpj: "identify",
  site: "website",
  tags: "website",
  demanda: "demand",
  noticias: "signals",
  vagas: "signals",
  cases: "match_cases",
};

export function stageStateOf(c: Pick<CompanyRow, "stage_states">, stage: Stage): StageState | null {
  return c.stage_states?.[stage]?.state ?? null;
}

export function infoStageStates(c: Pick<CompanyRow, "stage_states">): Partial<Record<InfoStage, StageState>> {
  const out: Partial<Record<InfoStage, StageState>> = {};
  for (const [info, stage] of Object.entries(INFO_TO_STAGE) as [Exclude<InfoStage, "manual">, Stage][]) {
    const state = stageStateOf(c, stage);
    if (state) out[info] = state;
  }
  return out;
}
