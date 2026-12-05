/**
 * Único ponto de chamada HTTP da interface.
 * - Base `/api` (cookie httpOnly `v4si_session`, credentials: "include").
 * - 401 → redireciona para /login.
 * - Erros → toast com `detail` (pt-BR, vindo do backend), salvo `silent: true`.
 * - Modo mock (NEXT_PUBLIC_MOCK=1): responde com src/mocks/handler.ts, sem rede.
 */
import { toast } from "sonner";
import { MOCK } from "./env";

export type Query = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : "Erro na requisição");
    this.status = status;
    this.detail = detail;
  }
  /** Para 409 de duplicidade: `{duplicate_of}` dentro de detail. */
  get duplicateOf(): { id: string; name: string } | null {
    const d = this.detail as { duplicate_of?: { id: string; name: string } } | null;
    return d && typeof d === "object" && d.duplicate_of ? d.duplicate_of : null;
  }
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  query?: Query;
  body?: unknown;
  form?: FormData;
  /** Não mostrar toast em erro (o chamador trata). */
  silent?: boolean;
}

function buildQuery(query?: Query): string {
  if (!query) return "";
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) {
      v.forEach((item) => sp.append(k, String(item)));
    } else {
      sp.set(k, String(v));
    }
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

function redirectToLogin(): void {
  if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.assign(`/login?next=${next}`);
  }
}

export async function api<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? "GET";
  const qs = buildQuery(opts.query);

  if (MOCK) {
    const { mockRequest } = await import("@/mocks/handler");
    try {
      return await mockRequest<T>(method, path, opts.query ?? {}, opts.body);
    } catch (err) {
      if (!opts.silent && err instanceof ApiError && !err.duplicateOf) {
        toast.error(typeof err.detail === "string" ? err.detail : err.message);
      }
      throw err;
    }
  }

  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (opts.form) {
    body = opts.form;
  } else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }

  let res: Response;
  try {
    res = await fetch(`/api${path}${qs}`, { method, headers, body, credentials: "include" });
  } catch {
    const err = new ApiError(0, "Não foi possível conectar ao servidor. Verifique sua conexão.");
    if (!opts.silent) toast.error(err.message);
    throw err;
  }

  if (res.status === 401) {
    redirectToLogin();
    throw new ApiError(401, "Sessão expirada. Entre novamente.");
  }

  if (!res.ok) {
    let detail: unknown = `Erro ${res.status}`;
    try {
      const json = (await res.json()) as { detail?: unknown };
      if (json && json.detail !== undefined) detail = json.detail;
    } catch {
      /* corpo não é JSON */
    }
    const err = new ApiError(res.status, detail);
    const isDuplicate = res.status === 409 && err.duplicateOf;
    if (!opts.silent && !isDuplicate) toast.error(typeof detail === "string" ? detail : err.message);
    throw err;
  }

  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** Download de arquivo (exportação). Usa a mesma origem, então o cookie de sessão vai junto. */
export async function download(path: string, query: Query, fallbackName: string): Promise<void> {
  if (MOCK) {
    const { mockDownload } = await import("@/mocks/handler");
    return mockDownload(path, query, fallbackName);
  }
  const res = await fetch(`/api${path}${buildQuery(query)}`, { credentials: "include" });
  if (res.status === 401) return redirectToLogin();
  if (!res.ok) {
    toast.error("Não foi possível gerar o arquivo.");
    return;
  }
  const blob = await res.blob();
  const cd = res.headers.get("Content-Disposition");
  const name = cd?.match(/filename="?([^";]+)"?/)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
