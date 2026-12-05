import { forwardRef, type HTMLAttributes, type TdHTMLAttributes, type ThHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** Tabela densa: linhas 40px, cabeçalho sticky, scroll horizontal no contêiner. */
export function TableWrap({ children, className, maxHeight }: { children: React.ReactNode; className?: string; maxHeight?: string }) {
  return (
    <div className={cn("relative overflow-auto scroll-thin", className)} style={maxHeight ? { maxHeight } : undefined}>
      {children}
    </div>
  );
}

export function DataTable({ className, ...rest }: HTMLAttributes<HTMLTableElement>) {
  return <table className={cn("w-full border-separate border-spacing-0 text-[13px]", className)} {...rest} />;
}

export function THead({ className, ...rest }: HTMLAttributes<HTMLTableSectionElement>) {
  return <thead className={cn("sticky top-0 z-10 bg-gray-50", className)} {...rest} />;
}

export const TH = forwardRef<HTMLTableCellElement, ThHTMLAttributes<HTMLTableCellElement>>(function TH({ className, ...rest }, ref) {
  return (
    <th
      ref={ref}
      className={cn(
        "h-[var(--header-h)] border-b border-gray-200 px-3 text-left align-middle text-[12px] font-medium whitespace-nowrap text-gray-700",
        className,
      )}
      {...rest}
    />
  );
});

export function TR({ className, ...rest }: HTMLAttributes<HTMLTableRowElement>) {
  return <tr className={cn("group h-[var(--row-h)] hover:bg-gray-50 data-[selected=true]:bg-v4-red-tint", className)} {...rest} />;
}

export function TD({ className, ...rest }: TdHTMLAttributes<HTMLTableCellElement>) {
  return <td className={cn("border-b border-gray-100 px-3 align-middle text-gray-900", className)} {...rest} />;
}
