"use client";
import { ChevronDown, Download } from "lucide-react";
import { download, type Query } from "@/lib/api";
import { Popover } from "@/components/ui/popover";
import { Button } from "@/components/ui/button";

export type ExportFormat = "csv" | "xlsx" | "json";

const FORMATS: { value: ExportFormat; label: string }[] = [
  { value: "csv", label: "CSV (.csv)" },
  { value: "xlsx", label: "Excel (.xlsx)" },
  { value: "json", label: "JSON (.json)" },
];

/** Exporta via GET /api/exports/companies com os filtros atuais e/ou ids selecionados. */
export function ExportMenu({
  query,
  label = "Exportar",
  size = "md",
  variant = "secondary",
}: {
  query: Query;
  label?: string;
  size?: "sm" | "md";
  variant?: "secondary" | "primary";
}) {
  return (
    <Popover
      label={label}
      width={190}
      align="end"
      trigger={({ open, toggle, id }) => (
        <Button variant={variant} size={size} onClick={toggle} aria-haspopup="menu" aria-expanded={open} aria-controls={open ? id : undefined}>
          <Download className="size-3.5" aria-hidden="true" />
          {label}
          <ChevronDown className="size-3.5 text-gray-600" aria-hidden="true" />
        </Button>
      )}
    >
      {(close) => (
        <ul role="menu" className="-m-3 py-1">
          {FORMATS.map((f) => (
            <li key={f.value} role="none">
              <button
                role="menuitem"
                type="button"
                className="flex h-8 w-full items-center px-3 text-left text-[13px] text-gray-900 hover:bg-gray-100"
                onClick={() => {
                  close();
                  void download("/exports/companies", { ...query, format: f.value }, `empresas.${f.value}`);
                }}
              >
                {f.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </Popover>
  );
}
