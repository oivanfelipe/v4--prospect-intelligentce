import { cn } from "@/lib/utils";

/** Score 0–100 com barra horizontal. `null` = ainda não calculado (desconhecido não é zero). */
export function ScoreBar({ value, className, showNumber = true }: { value: number | null; className?: string; showNumber?: boolean }) {
  if (value == null) return <span className="text-gray-500">—</span>;
  const v = Math.max(0, Math.min(100, value));
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      {showNumber && <span className="w-7 text-right font-mono text-[13px] font-medium text-gray-900 tabular-nums">{Math.round(v)}</span>}
      <span
        role="meter"
        aria-label={`Score ${Math.round(v)} de 100`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(v)}
        className="relative h-1.5 w-16 overflow-hidden rounded-full bg-gray-100"
      >
        <span className="absolute inset-y-0 left-0 rounded-full bg-gray-900" style={{ width: `${v}%` }} />
      </span>
    </span>
  );
}

/** Maturidade de marketing N0–N4: 5 barras crescentes; preenchidas até o nível. */
export function Maturity({ level, className }: { level: number | null; className?: string }) {
  if (level == null) return <span className="text-gray-500">—</span>;
  return (
    <span className={cn("inline-flex items-end gap-0.5", className)} role="img" aria-label={`Maturidade N${level} de 4`} title={`Maturidade N${level}`}>
      {[0, 1, 2, 3, 4].map((i) => (
        <span
          key={i}
          aria-hidden="true"
          className={cn("w-1 rounded-[1px]", i <= level ? "bg-gray-900" : "bg-gray-200")}
          style={{ height: `${5 + i * 2}px` }}
        />
      ))}
      <span className="ml-1.5 font-mono text-[12px] text-gray-700">N{level}</span>
    </span>
  );
}
