"use client";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

/**
 * Base de Sheet (painel lateral) e Dialog (modal centralizado):
 * Esc fecha, foco vai para o painel ao abrir e volta ao disparador ao fechar, scroll do body travado.
 */
function useModalBehaviour(open: boolean, onClose: () => void, panelRef: React.RefObject<HTMLDivElement | null>) {
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panelRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onCloseRef.current();
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      previouslyFocused?.focus?.();
    };
  }, [open, panelRef]);
}

export function Sheet({
  open,
  onClose,
  title,
  description,
  children,
  width = 880,
  side = "right",
  footer,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  width?: number;
  side?: "right" | "left";
  footer?: ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useModalBehaviour(open, onClose, panelRef);
  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex">
      <button type="button" aria-label="Fechar painel" className="absolute inset-0 bg-black/40" onClick={onClose} tabIndex={-1} />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        style={{ maxWidth: `${width}px` }}
        className={cn(
          "relative flex h-full w-full flex-col bg-white shadow-sheet outline-none",
          side === "right" ? "ml-auto" : "mr-auto",
        )}
      >
        <header className="flex items-start gap-3 border-b border-gray-200 px-5 py-3.5">
          <div className="min-w-0 flex-1">
            <h2 id={titleId} className="truncate text-[16px] leading-6 font-semibold text-gray-900">
              {title}
            </h2>
            {description && <div className="text-[12.5px] text-muted">{description}</div>}
          </div>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label="Fechar">
            <X className="size-4" aria-hidden="true" />
          </Button>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto scroll-thin">{children}</div>
        {footer && <footer className="flex items-center justify-end gap-2 border-t border-gray-200 bg-gray-50 px-5 py-3">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  width = 480,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  footer?: ReactNode;
  width?: number;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useModalBehaviour(open, onClose, panelRef);
  if (!open || typeof document === "undefined") return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      <button type="button" aria-label="Fechar" className="absolute inset-0 bg-black/40" onClick={onClose} tabIndex={-1} />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        style={{ maxWidth: `${width}px` }}
        className="relative w-full rounded-md bg-white shadow-pop outline-none"
      >
        <div className="px-5 pt-4 pb-3">
          <h2 id={titleId} className="text-[16px] leading-6 font-semibold text-gray-900">
            {title}
          </h2>
          {description && <div className="mt-1 text-[13px] text-gray-700">{description}</div>}
        </div>
        {children && <div className="px-5 pb-4">{children}</div>}
        {footer && <div className="flex justify-end gap-2 border-t border-gray-200 bg-gray-50 px-5 py-3 rounded-b-md">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}
