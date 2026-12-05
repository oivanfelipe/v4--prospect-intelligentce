"use client";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export interface SettingField {
  key: string;
  label: string;
  type: "number" | "text" | "bool";
  value: string | number | boolean;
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
          f.type === "bool" ? (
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
