import { ChevronLeft, ChevronRight } from "lucide-react";
import { Button } from "./button";
import { formatInt } from "@/lib/format";

export function Pagination({
  page,
  pageSize,
  total,
  onPageChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (p: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  return (
    <nav aria-label="Paginação" className="flex items-center justify-between gap-3 border-t border-gray-200 px-3 py-2 text-[12.5px] text-gray-700">
      <span className="tabular-nums">
        {total === 0 ? "Nenhum resultado" : `${formatInt((page - 1) * pageSize + 1)}–${formatInt(Math.min(page * pageSize, total))} de ${formatInt(total)}`}
      </span>
      <div className="flex items-center gap-1">
        <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => onPageChange(page - 1)} aria-label="Página anterior">
          <ChevronLeft className="size-3.5" aria-hidden="true" />
        </Button>
        <span className="px-2 tabular-nums">
          Página {page} de {pages}
        </span>
        <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => onPageChange(page + 1)} aria-label="Próxima página">
          <ChevronRight className="size-3.5" aria-hidden="true" />
        </Button>
      </div>
    </nav>
  );
}
