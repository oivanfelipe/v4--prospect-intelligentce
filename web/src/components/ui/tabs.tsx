"use client";
import { useRef, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";

export interface TabItem<T extends string> {
  value: T;
  label: string;
  count?: number;
}

/** Abas com setas do teclado (padrão WAI-ARIA tablist). */
export function Tabs<T extends string>({
  items,
  value,
  onChange,
  label,
  className,
}: {
  items: TabItem<T>[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  className?: string;
}) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  function onKey(e: KeyboardEvent<HTMLButtonElement>, idx: number) {
    let next = -1;
    if (e.key === "ArrowRight") next = (idx + 1) % items.length;
    if (e.key === "ArrowLeft") next = (idx - 1 + items.length) % items.length;
    if (e.key === "Home") next = 0;
    if (e.key === "End") next = items.length - 1;
    if (next >= 0) {
      e.preventDefault();
      onChange(items[next].value);
      refs.current[items[next].value]?.focus();
    }
  }

  return (
    <div role="tablist" aria-label={label} className={cn("flex gap-1 overflow-x-auto border-b border-gray-200 scroll-thin", className)}>
      {items.map((it, idx) => {
        const active = it.value === value;
        return (
          <button
            key={it.value}
            ref={(el) => {
              refs.current[it.value] = el;
            }}
            role="tab"
            type="button"
            id={`tab-${it.value}`}
            aria-selected={active}
            aria-controls={`panel-${it.value}`}
            tabIndex={active ? 0 : -1}
            onClick={() => onChange(it.value)}
            onKeyDown={(e) => onKey(e, idx)}
            className={cn(
              "-mb-px inline-flex h-9 shrink-0 items-center gap-1.5 border-b-2 px-3 text-[13px] font-medium transition-colors",
              active ? "border-v4-red text-gray-900" : "border-transparent text-gray-600 hover:text-gray-900",
            )}
          >
            {it.label}
            {it.count !== undefined && (
              <span className="rounded-sm bg-gray-100 px-1 font-mono text-[11px] text-gray-700 tabular-nums">{it.count}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}
