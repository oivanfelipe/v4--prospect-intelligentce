import { X } from "lucide-react";
import { cn } from "@/lib/utils";

export type Tone = "neutral" | "success" | "success-outline" | "warning" | "danger" | "info" | "black" | "red" | "outline";

const tones: Record<Tone, string> = {
  neutral: "bg-neutral-soft text-neutral-ink border-neutral-line",
  success: "bg-success-soft text-success-ink border-success-line",
  "success-outline": "bg-white text-success-ink border-success",
  warning: "bg-warning-soft text-warning-ink border-warning-line",
  danger: "bg-danger-soft text-danger-ink border-danger-line",
  info: "bg-info-soft text-info-ink border-info-line",
  black: "bg-black text-white border-black",
  red: "bg-v4-red-dark text-white border-v4-red-dark",
  outline: "bg-white text-gray-900 border-gray-400",
};

export function Badge({
  tone = "neutral",
  className,
  children,
  title,
}: {
  tone?: Tone;
  className?: string;
  children: React.ReactNode;
  title?: string;
}) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex h-5 items-center gap-1 rounded-sm border px-1.5 text-[11.5px] leading-none font-medium whitespace-nowrap",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/** Filtro ativo removível. */
export function Chip({
  children,
  onRemove,
  removeLabel,
}: {
  children: React.ReactNode;
  onRemove?: () => void;
  removeLabel?: string;
}) {
  return (
    <span className="inline-flex h-6 items-center gap-1 rounded-sm border border-gray-300 bg-gray-50 pr-0.5 pl-2 text-[12px] text-gray-800">
      {children}
      {onRemove && (
        <button
          type="button"
          onClick={onRemove}
          aria-label={removeLabel ?? "Remover filtro"}
          className="inline-flex size-5 items-center justify-center rounded-sm text-gray-600 hover:bg-gray-200 hover:text-gray-900"
        >
          <X className="size-3" aria-hidden="true" />
        </button>
      )}
    </span>
  );
}

export type StatusTone = "success" | "warning" | "danger" | "info" | "neutral" | "red";
const dot: Record<StatusTone, string> = {
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  info: "bg-info",
  neutral: "bg-neutral",
  red: "bg-v4-red",
};

/** Bolinha de estado + texto (status de processamento, integrações). */
export function StatusDot({ tone = "neutral", label, className }: { tone?: StatusTone; label: string; className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-[13px] text-gray-800", className)}>
      <span className={cn("size-2 rounded-full", dot[tone])} aria-hidden="true" />
      {label}
    </span>
  );
}
