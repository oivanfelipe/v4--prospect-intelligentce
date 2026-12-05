"use client";
import { useId, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/** Tooltip acessível: aparece em hover e foco; o texto é ligado via aria-describedby. */
export function Tooltip({ content, children, side = "top", className }: { content: ReactNode; children: ReactNode; side?: "top" | "bottom"; className?: string }) {
  const id = useId();
  return (
    <span className={cn("group/tt relative inline-flex", className)}>
      <span aria-describedby={id} className="inline-flex">
        {children}
      </span>
      <span
        id={id}
        role="tooltip"
        className={cn(
          "pointer-events-none invisible absolute left-1/2 z-50 w-max max-w-72 -translate-x-1/2 rounded-md bg-gray-900 px-2.5 py-1.5 text-[12px] leading-4 text-white opacity-0 shadow-pop transition-opacity",
          "group-hover/tt:visible group-hover/tt:opacity-100 group-focus-within/tt:visible group-focus-within/tt:opacity-100",
          side === "top" ? "bottom-full mb-1.5" : "top-full mt-1.5",
        )}
      >
        {content}
      </span>
    </span>
  );
}
