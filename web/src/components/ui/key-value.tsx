import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function KeyValue({ items, cols = 2, className }: { items: { label: string; value: ReactNode; title?: string }[]; cols?: 1 | 2 | 3; className?: string }) {
  return (
    <dl
      className={cn(
        "grid gap-x-6 gap-y-2.5 text-[13px]",
        cols === 1 && "grid-cols-1",
        cols === 2 && "grid-cols-1 sm:grid-cols-2",
        cols === 3 && "grid-cols-1 sm:grid-cols-2 xl:grid-cols-3",
        className,
      )}
    >
      {items.map((it) => (
        <div key={it.label} className="min-w-0 border-b border-gray-100 pb-2">
          <dt className="text-[12px] text-muted">{it.label}</dt>
          <dd className="mt-0.5 min-w-0 break-words text-gray-900" title={it.title}>
            {it.value ?? "—"}
          </dd>
        </div>
      ))}
    </dl>
  );
}
