"use client";
import { useEffect, useMemo, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Input, Select } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export interface SettingField {
  key: string;
  label: string;
  type: "number" | "text" | "bool" | "select";
  value: string | number | boolean;
  options?: { value: string; label: string }[];
  help?: string;
  min?: number;
  max?: number;
  step?: number;
}

/** Bloco de configurações simples: edita valores e grava com PUT /api/settings {key, value}. */
export function SettingsCard({ fields, columns = 1 }: { fields: SettingField[]; columns?: 1 | 2 }) {
  const qc = useQueryClient();
  const [values, setValues] = useState<Record<string, string | number | boolean>>(() => Object.fromEntries(fields.map((f) => [f.key, f.value])));
  // Reinicializa só quando os valores vindos do servidor mudam (não a cada render do pai).
  const signature = JSON.stringify(fields.map((f) => [f.key, f.value]));
  useEffect(() => {
    setValues(Object.fromEntries(fields.map((f) => [f.key, f.value])));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [signature]);

  const dirty = fields.filter((f) => values[f.key] !== f.value);
  const save = useMutation({
    mutationFn: () => Promise.all(dirty.map((f) => api("/settings", { method: "PUT", body: { key: f.key, value: values[f.key] } }))),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["processing"] });
    },
  });

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (dirty.length) save.mutate();
      }}
    >
      <div className={cn("grid gap-x-4 gap-y-3", columns === 2 && "sm:grid-cols-2")}>
        {fields.map((f) =>
          f.type === "select" ? (
            <Field key={f.key} label={f.label} hint={f.help}>
              {(id) => (
                <Select
                  id={id}
                  value={String(values[f.key] ?? "")}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
                  options={f.options ?? []}
                />
              )}
            </Field>
          ) : f.type === "bool" ? (
            <label key={f.key} className="flex items-start gap-2 text-[13px] text-gray-900">
              <Checkbox className="mt-0.5" checked={!!values[f.key]} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.checked }))} />
              <span>
                {f.label}
                {f.help && <span className="block text-[12px] text-muted">{f.help}</span>}
              </span>
            </label>
          ) : (
            <Field key={f.key} label={f.label} hint={f.help}>
              {(id) => (
                <Input
                  id={id}
                  type={f.type === "number" ? "number" : "text"}
                  min={f.min}
                  max={f.max}
                  step={f.step}
                  className="tabular-nums"
                  value={String(values[f.key] ?? "")}
                  onChange={(e) => setValues((v) => ({ ...v, [f.key]: f.type === "number" ? Number(e.target.value) : e.target.value }))}
                />
              )}
            </Field>
          ),
        )}
      </div>
      <div className="flex items-center gap-3">
        <Button type="submit" variant="primary" size="sm" disabled={dirty.length === 0} loading={save.isPending}>
          Salvar alterações
        </Button>
        {dirty.length > 0 && <span className="text-[12px] text-gray-700">{dirty.length} alteração(ões) pendente(s)</span>}
      </div>
    </form>
  );
}

/** Editor de um mapa numérico (ex.: pesos do score, bandas de prioridade). Grava o objeto inteiro. */
export function MapSettingCard({
  settingKey,
  entries,
  value,
  step = 1,
  min,
  max,
  requiredSum,
  help,
}: {
  settingKey: string;
  entries: { key: string; label: string }[];
  value: Record<string, number>;
  step?: number;
  min?: number;
  max?: number;
  /** Se informado, a soma precisa ser exatamente este valor para salvar. */
  requiredSum?: number;
  help?: string;
}) {
  const qc = useQueryClient();
  const signature = JSON.stringify(entries.map((e) => [e.key, value[e.key]]));
  const initial = useMemo(() => Object.fromEntries(entries.map((e) => [e.key, Number(value[e.key] ?? 0)])), [signature]); // eslint-disable-line react-hooks/exhaustive-deps
  const [values, setValues] = useState<Record<string, number>>(initial);
  useEffect(() => setValues(initial), [initial]);

  const total = entries.reduce((acc, e) => acc + Number(values[e.key] ?? 0), 0);
  const sumOk = requiredSum === undefined || Math.abs(total - requiredSum) < 1e-9;
  const dirty = entries.some((e) => Number(values[e.key]) !== Number(initial[e.key]));
  const save = useMutation({
    mutationFn: () => api("/settings", { method: "PUT", body: { key: settingKey, value: Object.fromEntries(entries.map((e) => [e.key, Number(values[e.key])])) } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["settings"] });
      qc.invalidateQueries({ queryKey: ["processing"] });
    },
  });

  return (
    <form
      className="space-y-3"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (dirty && sumOk) save.mutate();
      }}
    >
      <div className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
        {entries.map((e) => (
          <Field key={e.key} label={e.label}>
            {(id) => (
              <Input
                id={id}
                type="number"
                min={min}
                max={max}
                step={step}
                className="tabular-nums"
                value={String(values[e.key] ?? "")}
                onChange={(ev) => setValues((v) => ({ ...v, [e.key]: Number(ev.target.value) }))}
              />
            )}
          </Field>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        {requiredSum !== undefined && <Badge tone={sumOk ? "success" : "danger"}>Soma: {Math.round(total * 100) / 100} / {requiredSum}</Badge>}
        {!sumOk && <span role="alert" className="text-[13px] text-danger-ink">A soma precisa ser exatamente {requiredSum} para salvar.</span>}
        {help && <span className="text-[12px] text-muted">{help}</span>}
        <Button type="submit" variant="primary" size="sm" disabled={!dirty || !sumOk} loading={save.isPending} className="ml-auto">
          Salvar
        </Button>
      </div>
    </form>
  );
}
