"use client";
import type { CompanyDetail, Evidence, SearchDemand, Technology } from "@/lib/types";
import { formatBRL, formatDate, formatInt, formatPercent, hostOf } from "@/lib/format";
import { financialStatusLabel, seoCheckLabel, sourceTypeLabel, techLabel, techStatusLabel, ticketLabel } from "@/lib/labels";
import { stageStateOf } from "@/lib/stages";
import { Badge, type Tone } from "@/components/ui/badge";
import { EmptyState } from "@/components/ui/empty-state";
import { KeyValue } from "@/components/ui/key-value";
import { Section } from "@/components/ui/page-header";
import { DataTable, TD, TH, THead, TR, TableWrap } from "@/components/ui/table";
import { AlertTriangle, Info, Newspaper } from "lucide-react";

const CADASTRAL_LABELS: Record<string, string> = {
  razao_social: "Razão social",
  nome_fantasia: "Nome fantasia",
  situacao: "Situação cadastral",
  situacao_cadastral: "Situação cadastral",
  data_abertura: "Data de abertura",
  porte: "Porte",
  natureza_juridica: "Natureza jurídica",
  cnae: "CNAE principal",
  cnae_principal: "CNAE principal",
  capital_social: "Capital social",
  mei: "MEI",
  simples: "Simples Nacional",
  municipio: "Município",
  uf: "UF",
};

const BUSINESS_LABELS: Record<string, string> = {
  products: "Produtos e serviços",
  audience: "Público",
  clients: "Clientes citados no site",
  regions: "Regiões de atuação",
  structure: "Estrutura",
};

const fmtVal = (v: unknown): string => {
  if (v === null || v === undefined || v === "") return "—";
  if (typeof v === "boolean") return v ? "Sim" : "Não";
  if (typeof v === "number") return formatInt(v);
  if (Array.isArray(v)) return v.map(String).join(", ") || "—";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
};

/** Lista simples; aceita `undefined`, lista vazia ou um valor que não é lista. */
function List({ items, empty = "Não identificado" }: { items?: unknown; empty?: string }) {
  const list = Array.isArray(items) ? items.filter((i) => i !== null && i !== undefined && i !== "").map(String) : [];
  if (list.length === 0) return <p className="text-[13px] text-gray-700">{empty}</p>;
  return (
    <ul className="list-disc space-y-1 pl-4 text-[13px] text-gray-900">
      {list.map((i, idx) => (
        <li key={`${i}-${idx}`}>{i}</li>
      ))}
    </ul>
  );
}

/** Texto de negócio vindo do perfil: lista, objeto {valor, ...} ou string. */
function businessValue(v: unknown): unknown {
  if (v && typeof v === "object" && !Array.isArray(v) && "valor" in v) return (v as { valor: unknown }).valor;
  return v;
}

/* ---------- Empresa ---------- */
export function CompanyTab({ c }: { c: CompanyDetail }) {
  const p = c.profile ?? {};
  const fin = p.financial ?? {};
  const ticket = p.ticket ?? {};
  const business = (p.business ?? {}) as Record<string, unknown>;
  const cad = Object.entries(p.cadastral ?? {});
  const finStatus = fin.status ?? c.financial_status;
  const potential = ticket.potential ?? c.ticket_potential;
  return (
    <div className="space-y-7">
      <Section title="Dados cadastrais" description="Fonte: BrasilAPI (cadastro público do CNPJ).">
        {cad.length > 0 ? (
          <KeyValue cols={3} items={cad.map(([k, v]) => ({ label: CADASTRAL_LABELS[k] ?? k.replace(/_/g, " "), value: fmtVal(v) }))} />
        ) : (
          <p className="text-[13px] text-gray-700">Sem dados cadastrais. Informe o CNPJ para consultar.</p>
        )}
      </Section>

      <Section title="Situação financeira e elegibilidade">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={finStatus === "inelegivel_confirmado" ? "danger" : finStatus === "elegivel_confirmado" ? "success" : "neutral"}>
              {financialStatusLabel[finStatus]}
            </Badge>
          </div>
          {!c.revenue_confirmed && (
            <p role="note" className="flex items-start gap-2 rounded-md border border-warning-line bg-warning-soft px-3 py-2 text-[13px] text-warning-ink">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              Faturamento não confirmado. A elegibilidade usa sinais públicos e pode mudar com dado oficial ou informação manual verificada.
            </p>
          )}
          <List items={fin.reasons} empty="Sem motivos registrados." />
        </div>
      </Section>

      <div className="grid gap-7 lg:grid-cols-2">
        <Section title="Ticket">
          <p className="mb-2 text-[13px]">
            Potencial: <span className="font-medium">{ticketLabel[potential] ?? "—"}</span>
          </p>
          <List items={ticket.reasons} />
          {Array.isArray(ticket.prices) && ticket.prices.length > 0 && (
            <div className="mt-3">
              <p className="text-[12px] text-muted">Preços públicos encontrados (apenas evidência)</p>
              <ul className="mt-1 space-y-1 text-[12.5px] text-gray-900">
                {ticket.prices.slice(0, 5).map((pr, i) => (
                  <li key={`${pr.texto}-${i}`}>
                    <span className="font-medium tabular-nums">{pr.texto ?? formatBRL(pr.valor)}</span>
                    {pr.pagina && <span className="text-gray-700"> · {hostOf(pr.pagina)}</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Section>
        <Section title="Negócio">
          <div className="space-y-3">
            {Object.entries(BUSINESS_LABELS).map(([key, label]) => (
              <div key={key}>
                <p className="text-[12px] text-muted">{label}</p>
                <List items={businessValue(business[key])} />
              </div>
            ))}
            {typeof business.business_model === "string" && (
              <p className="text-[13px]">Modelo: <span className="font-medium">{business.business_model}</span></p>
            )}
          </div>
        </Section>
      </div>

      <div className="grid gap-7 lg:grid-cols-2">
        <Section title="Identificadores e contatos" description="Contato profissional público. Não use dados pessoais além do necessário.">
          <KeyValue
            cols={1}
            items={[
              { label: "Telefone", value: c.phone ?? "—" },
              { label: "Identificadores", value: c.identifiers.length ? c.identifiers.map((i) => `${i.kind}: ${i.value}`).join(" · ") : "—" },
              {
                label: "Contatos",
                value: c.contacts.length
                  ? c.contacts.map((k) => [k.name, k.role, k.email, k.phone].filter(Boolean).join(" · ")).join(" | ")
                  : "—",
              },
            ]}
          />
        </Section>
        <Section title="Endereços">
          <List
            items={c.addresses.map((a) => {
              const parts = [a.street, a.number, a.district, [a.city, a.state].filter(Boolean).join("/"), a.zip].filter(Boolean);
              return parts.join(", ");
            }).filter(Boolean)}
            empty="Sem endereço cadastrado."
          />
        </Section>
      </div>
    </div>
  );
}

/* ---------- Diagnóstico digital ---------- */
const techTone: Record<Technology["status"], Tone> = {
  detectada: "success",
  nao_detectada: "neutral",
  inconclusiva: "warning",
  nao_analisada: "outline",
};

export function DigitalTab({ c }: { c: CompanyDetail }) {
  if (stageStateOf(c, "website") === "ignorada") {
    return <EmptyState title="Empresa sem site" description="Não há site para analisar. Adicione o endereço em Informações manuais ou edite o cadastro." />;
  }
  const marketing = c.profile?.marketing ?? {};
  const seo = marketing.seo;
  const checks = seo?.checks ? Object.entries(seo.checks) : [];
  return (
    <div className="space-y-7">
      <Section title="Tecnologias" description="Cada item traz o método usado e a página onde foi encontrado.">
        {c.technologies.length === 0 ? (
          <EmptyState title="Nenhuma análise de tecnologia ainda" description="A análise do site roda na etapa Site do processamento." />
        ) : (
          <TableWrap>
            <DataTable aria-label="Tecnologias detectadas">
              <THead>
                <tr>
                  <TH>Tecnologia</TH>
                  <TH>Status</TH>
                  <TH>Evidência</TH>
                  <TH>Método</TH>
                  <TH>Página</TH>
                </tr>
              </THead>
              <tbody>
                {c.technologies.map((t) => (
                  <TR key={t.tech_key}>
                    <TD className="font-medium">{techLabel[t.tech_key] ?? t.name}</TD>
                    <TD>
                      <Badge tone={techTone[t.status] ?? "neutral"}>{techStatusLabel[t.status] ?? t.status}</Badge>
                    </TD>
                    <TD className="max-w-[320px] text-gray-800"><span className="line-clamp-2">{t.evidence ?? "—"}</span></TD>
                    <TD className="text-gray-700">{t.method ?? "—"}</TD>
                    <TD>
                      {t.page_url ? (
                        <a href={t.page_url} target="_blank" rel="noopener noreferrer" className="text-[12.5px] text-gray-900 underline-offset-2 hover:underline">
                          {hostOf(t.page_url)}
                          <span className="sr-only"> (abre em nova aba)</span>
                        </a>
                      ) : (
                        "—"
                      )}
                    </TD>
                  </TR>
                ))}
              </tbody>
            </DataTable>
          </TableWrap>
        )}
      </Section>

      <div className="grid gap-7 lg:grid-cols-3">
        <Section title="Maturidade de marketing">
          <p className="text-[13px]">Nível: <span className="font-mono font-medium">{c.marketing_maturity == null ? "—" : `N${c.marketing_maturity}`}</span> de N4</p>
          <div className="mt-2">
            <List items={marketing.reasons} />
          </div>
        </Section>
        <Section title="SEO técnico">
          {seo?.score != null ? (
            <>
              <p className="mb-2 text-[13px]">Pontuação: <span className="font-medium tabular-nums">{formatPercent(seo.score)}</span></p>
              <ul className="grid grid-cols-1 gap-1 text-[12.5px]">
                {checks.map(([k, ok]) => (
                  <li key={k} className="flex items-center justify-between gap-2">
                    <span className="text-gray-800">{seoCheckLabel[k] ?? k}</span>
                    <Badge tone={ok ? "success" : "warning"}>{ok ? "OK" : "Ausente"}</Badge>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="text-[13px] text-gray-700">SEO não analisado.</p>
          )}
        </Section>
        <Section title="Páginas analisadas">
          {c.pages.length === 0 ? (
            <p className="text-[13px] text-gray-700">Nenhuma página registrada.</p>
          ) : (
            <ul className="space-y-1.5 text-[13px]">
              {c.pages.map((pg) => (
                <li key={pg.url} className="flex items-baseline gap-2">
                  {pg.page_type && <Badge tone="outline">{pg.page_type}</Badge>}
                  <a href={pg.url} target="_blank" rel="noopener noreferrer" className="truncate text-gray-900 underline-offset-2 hover:underline" title={pg.url}>
                    {pg.title ?? pg.url}
                  </a>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
    </div>
  );
}

/* ---------- Demanda ---------- */
export function DemandTab({ c }: { c: CompanyDetail }) {
  const unavailable = stageStateOf(c, "demand") === "indisponivel";
  return (
    <div className="space-y-4">
      <p role="note" className="flex items-start gap-2 rounded-md border border-info-line bg-info-soft px-3 py-2 text-[13px] text-info-ink">
        <Info className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
        Volume de buscas mostra interesse no tema, não compradores. Use como sinal de mercado, não como prova de demanda.
      </p>
      {unavailable && c.search_demand.length === 0 ? (
        <EmptyState title="Demanda indisponível" description="Google Ads não configurado. Configure a integração em Administração · Integrações." />
      ) : c.search_demand.length === 0 ? (
        <EmptyState title="Sem palavras-chave analisadas" description="A etapa de demanda ainda não gerou resultados para esta empresa." />
      ) : (
        <TableWrap>
          <DataTable aria-label="Demanda por palavra-chave">
            <THead>
              <tr>
                <TH>Palavra-chave</TH>
                <TH className="text-right">Volume mensal</TH>
                <TH>Competição</TH>
                <TH className="text-right">CPC (faixa)</TH>
                <TH>Intenção</TH>
              </tr>
            </THead>
            <tbody>
              {c.search_demand.map((d: SearchDemand) => (
                <TR key={d.keyword}>
                  <TD className="font-medium">{d.keyword}</TD>
                  <TD className="text-right tabular-nums">
                    {d.avg_monthly_searches != null
                      ? formatInt(d.avg_monthly_searches)
                      : d.range_low != null && d.range_high != null
                        ? `${formatInt(d.range_low)}–${formatInt(d.range_high)}`
                        : "—"}
                  </TD>
                  <TD className="capitalize">{d.competition ?? "—"}</TD>
                  <TD className="text-right tabular-nums">
                    {d.low_bid != null && d.high_bid != null ? `${formatBRL(d.low_bid, true)} – ${formatBRL(d.high_bid, true)}` : "—"}
                  </TD>
                  <TD className="capitalize">{d.intent ?? "—"}</TD>
                </TR>
              ))}
            </tbody>
          </DataTable>
        </TableWrap>
      )}
    </div>
  );
}

/* ---------- Notícias e vagas ---------- */
export function NewsTab({ c }: { c: CompanyDetail }) {
  if (c.signals.length === 0) {
    return <EmptyState icon={<Newspaper />} title="Nenhuma notícia ou vaga encontrada" description="Sinais públicos recentes aparecem aqui com data, fonte e link." />;
  }
  const sorted = [...c.signals].sort((a, b) => (b.published_at ?? "").localeCompare(a.published_at ?? ""));
  return (
    <ol className="divide-y divide-gray-200 border-y border-gray-200">
      {sorted.map((s, i) => (
        <li key={`${s.title}-${i}`} className="grid grid-cols-[88px_minmax(0,1fr)] gap-4 py-3">
          <div className="space-y-1">
            <p className="text-[12.5px] text-gray-700 tabular-nums">{formatDate(s.published_at)}</p>
            <Badge tone={s.kind === "vaga" ? "info" : "neutral"}>{s.kind === "vaga" ? "Vaga" : "Notícia"}</Badge>
          </div>
          <div className="min-w-0">
            {s.url ? (
              <a href={s.url} target="_blank" rel="noopener noreferrer" className="text-[14px] font-medium text-gray-900 underline-offset-2 hover:underline">
                {s.title}
                <span className="sr-only"> (abre em nova aba)</span>
              </a>
            ) : (
              <p className="text-[14px] font-medium text-gray-900">{s.title}</p>
            )}
            {s.summary && <p className="mt-0.5 line-clamp-2 text-[12.5px] text-gray-800">{s.summary.replace(/&nbsp;/g, " ")}</p>}
            <p className="text-[12.5px] text-muted">Fonte: {s.source ?? "—"}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

/* ---------- Cases ---------- */
export function CasesTab({ c }: { c: CompanyDetail }) {
  if (c.case_matches.length === 0) {
    return <EmptyState title="Nenhum case suficientemente compatível" description="Cases só entram quando segmento, porte e dor combinam. Não forçamos uma correspondência fraca." />;
  }
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {c.case_matches.slice(0, 3).map((m) => (
        <article key={m.case_id} className="space-y-3 rounded-md border border-gray-200 p-4">
          <header className="flex items-start justify-between gap-3">
            <h4 className="text-[14px] font-semibold text-gray-900">{m.public_name ?? `Case #${m.case_id}`}</h4>
            <Badge tone="black">Compatibilidade {Math.round(m.score)}</Badge>
          </header>
          {m.reason && <p className="text-[13px] text-gray-900">{m.reason}</p>}
          {m.metrics && m.metrics.length > 0 && (
            <dl className="grid grid-cols-2 gap-2 rounded-sm bg-gray-50 p-3 text-[13px]">
              {m.metrics.map((k, i) => (
                <div key={`${k.name ?? "m"}-${i}`}>
                  <dt className="text-[12px] text-muted">{k.name ?? "Indicador"}</dt>
                  <dd className="font-medium tabular-nums">
                    {fmtVal(k.value)}
                    {k.change != null && <span className="ml-1 text-[12px] font-normal text-gray-700">({fmtVal(k.change)})</span>}
                  </dd>
                </div>
              ))}
            </dl>
          )}
          {m.limitations && (
            <p className="text-[12.5px] text-gray-700">
              <span className="font-medium">Limitações:</span> {m.limitations}
            </p>
          )}
        </article>
      ))}
    </div>
  );
}

/* ---------- Evidências ---------- */
export function EvidenceTab({ evidence }: { evidence: Evidence[] }) {
  if (evidence.length === 0) return <EmptyState title="Sem evidências registradas" description="Toda informação coletada gera uma evidência com fonte, método e data." />;
  return (
    <TableWrap>
      <DataTable aria-label="Evidências">
        <THead>
          <tr>
            <TH>Campo</TH>
            <TH>Valor</TH>
            <TH>Fonte</TH>
            <TH>Método</TH>
            <TH>Coletado em</TH>
            <TH className="text-right">Confiança</TH>
          </tr>
        </THead>
        <tbody>
          {evidence.map((e) => {
            const text = typeof e.value === "string" ? e.value : JSON.stringify(e.value);
            return (
              <TR key={e.id} className={e.superseded ? "opacity-60" : undefined}>
                <TD className="font-mono text-[12.5px]">
                  {e.field}
                  {e.superseded && <span className="ml-2 text-[11px] text-muted">(substituída)</span>}
                </TD>
                <TD className="max-w-[280px] truncate" title={text ?? ""}>
                  {text ?? "—"}
                </TD>
                <TD>
                  {sourceTypeLabel[e.source_type] ?? e.source_type}
                  {e.source_url && (
                    <a href={e.source_url} target="_blank" rel="noopener noreferrer" className="ml-1.5 text-[12px] text-gray-700 underline-offset-2 hover:underline">
                      {hostOf(e.source_url)}
                      <span className="sr-only"> (abre em nova aba)</span>
                    </a>
                  )}
                </TD>
                <TD className="text-gray-700">{e.method ?? "—"}</TD>
                <TD className="whitespace-nowrap text-gray-700">{formatDate(e.collected_at)}</TD>
                <TD className="text-right tabular-nums">{formatPercent(e.confidence)}</TD>
              </TR>
            );
          })}
        </tbody>
      </DataTable>
    </TableWrap>
  );
}
