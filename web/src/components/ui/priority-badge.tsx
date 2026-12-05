import type { Priority } from "@/lib/types";
import { priorityBadgeTitle } from "@/lib/labels";
import { cn } from "@/lib/utils";

/** A: vermelho V4 (fundo #CC0000 para contraste AA com texto branco); B: preto; C: cinza; D: contorno. */
const styles: Record<Priority, string> = {
  A: "bg-v4-red-dark text-white border-v4-red-dark",
  B: "bg-black text-white border-black",
  C: "bg-gray-200 text-gray-800 border-gray-200",
  D: "bg-white text-gray-700 border-gray-400",
};

export function PriorityBadge({
  priority,
  provisional = false,
  className,
}: {
  priority: Priority | null;
  provisional?: boolean;
  className?: string;
}) {
  if (!priority) return <span className="text-gray-500">—</span>;
  return (
    <span className="inline-flex items-center gap-1">
      <span
        title={priorityBadgeTitle(priority)}
        aria-label={priorityBadgeTitle(priority)}
        className={cn(
          "inline-flex size-5 items-center justify-center rounded-sm border text-[12px] font-semibold",
          styles[priority],
          className,
        )}
      >
        {priority}
      </span>
      {provisional && <span className="text-[11.5px] text-muted">provisório</span>}
    </span>
  );
}
