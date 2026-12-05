/** Interpreta a entrada única da pesquisa individual: CNPJ, site ou nome. */
export interface QuickInput {
  name: string;
  cnpj?: string;
  website?: string;
}

export function parseQuickInput(raw: string): QuickInput {
  const q = raw.trim();
  const digits = q.replace(/\D/g, "");
  if (digits.length === 14 && /^[\d./\-\s]+$/.test(q)) {
    return { name: `CNPJ ${q}`, cnpj: digits };
  }
  if (/^(https?:\/\/)?(www\.)?[a-z0-9-]+\.[a-z.]{2,}(\/\S*)?$/i.test(q) && !/\s/.test(q)) {
    const host = q.replace(/^https?:\/\//i, "").replace(/^www\./i, "").split("/")[0];
    return { name: host, website: q.startsWith("http") ? q : `https://${q}` };
  }
  return { name: q };
}

export const TERMINAL_STATUSES = ["pronta", "reprovada", "falha_definitiva", "em_revisao"] as const;
