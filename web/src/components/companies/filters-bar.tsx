"use client";
import { useEffect, useState } from "react";
import { Filter, X } from "lucide-react";
import { FILTERS, describeFilter, type FilterDef } from "@/lib/company-filters";
import { Popover } from "@/components/ui/popover";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Field, Input, Select } from "@/components/ui/input";

function FilterField({ def, value, onCommit }: { def: FilterDef; value: string; onCommit: (v: string) => void }) {
  const [local, setLocal] = useState(value);
  useEffect(() => setLocal(value), [value]);

  if (def.kind === "bool") {
    return (
      <label className="flex h-8 cursor-pointer items-center gap-2 text-[13px] text-gray-900">
        <Checkbox checked={value === "1"} onChange={(e) => onCommit(e.target.checked ? "1" : "")} />
        {def.label}
      </label>
    );
  }
  if (def.kind === "select") {
    return (
      <Field label={def.label}>
        {(id) => (
          <Select id={id} value={value} onChange={(e) => onCommit(e.target.value)} placeholder="Todos" options={def.options ?? []} />
        )}
      </Field>
    );
  }
  return (
    <Field label={def.label}>
      {(id) => (
        <Input
          id={id}
          type={def.kind === "number" ? "number" : "text"}
          min={def.min}
          max={def.max}
          placeholder={def.placeholder}
          value={local}
          onChange={(e) => setLocal(e.target.value)}
          onBlur={() => local !== value && onCommit(local.trim())}
          onKeyDown={(e) => e.key === "Enter" && onCommit(local.trim())}
        />
      )}
    </Field>
  );
}

/** Filtros combináveis: painel "Filtros" + chips removíveis. Cada mudança vai para a URL. */
export function FiltersBar({
  filters,
  onSetFilter,
  onClearAll,
}: {
  filters: Record<string, string>;
  onSetFilter: (key: string, value: string) => void;
  onClearAll: () => void;
}) {
  const active = Object.entries(filters).filter(([, v]) => v !== "");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Popover
        label="Filtros avançados"
        width={560}
        trigger={({ open, toggle, id }) => (
          <Button variant="secondary" onClick={toggle} aria-expanded={open} aria-controls={open ? id : undefined}>
            <Filter className="size-3.5" aria-hidden="true" />
            Filtros
            {active.length > 0 && (
              <span className="rounded-sm bg-v4-red-dark px-1 font-mono text-[11px] leading-4 text-white tabular-nums">{active.length}</span>
            )}
          </Button>
        )}
      >
        <div className="grid grid-cols-2 gap-x-4 gap-y-3">
          {FILTERS.map((def) => (
            <FilterField key={def.key} def={def} value={filters[def.key] ?? ""} onCommit={(v) => onSetFilter(def.key, v)} />
          ))}
        </div>
        <div className="mt-3 flex justify-end border-t border-gray-200 pt-3">
          <Button variant="ghost" size="sm" onClick={onClearAll} disabled={active.length === 0}>
            Limpar filtros
          </Button>
        </div>
      </Popover>

      {active.map(([key, value]) => (
        <Chip key={key} onRemove={() => onSetFilter(key, "")} removeLabel={`Remover filtro ${describeFilter(key, value)}`}>
          {describeFilter(key, value)}
        </Chip>
      ))}
      {active.length > 1 && (
        <button type="button" onClick={onClearAll} className="inline-flex items-center gap-1 text-[12.5px] text-gray-700 hover:text-gray-900 hover:underline">
          <X className="size-3" aria-hidden="true" />
          Limpar tudo
        </button>
      )}
    </div>
  );
}
