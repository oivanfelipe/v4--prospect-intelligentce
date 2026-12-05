"use client";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/** Painel flutuante acionado por botão. Fecha com Esc e clique fora. */
export function Popover({
  trigger,
  children,
  align = "start",
  width = 320,
  label,
  open: controlledOpen,
  onOpenChange,
}: {
  trigger: (props: { open: boolean; toggle: () => void; id: string }) => ReactNode;
  children: ReactNode | ((close: () => void) => ReactNode);
  align?: "start" | "end";
  width?: number;
  label?: string;
  open?: boolean;
  onOpenChange?: (v: boolean) => void;
}) {
  const [internal, setInternal] = useState(false);
  const open = controlledOpen ?? internal;
  const setOpen = (v: boolean) => {
    onOpenChange?.(v);
    if (controlledOpen === undefined) setInternal(v);
  };
  const wrapRef = useRef<HTMLDivElement>(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    function onDown(e: MouseEvent) {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  return (
    <div ref={wrapRef} className="relative inline-flex">
      {trigger({ open, toggle: () => setOpen(!open), id })}
      {open && (
        <div
          id={id}
          role="dialog"
          aria-label={label}
          style={{ width: `${width}px` }}
          className={cn(
            "absolute top-full z-40 mt-1.5 max-h-[70vh] overflow-y-auto rounded-md border border-gray-200 bg-white p-3 shadow-pop scroll-thin",
            align === "end" ? "right-0" : "left-0",
          )}
        >
          {typeof children === "function" ? children(() => setOpen(false)) : children}
        </div>
      )}
    </div>
  );
}

export interface MenuItem {
  label: string;
  icon?: ReactNode;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
  separatorBefore?: boolean;
}

/** Menu de ações (role=menu) sobre o Popover. */
export function Menu({ items, label, trigger }: { items: MenuItem[]; label: string; trigger: ReactNode }) {
  return (
    <Popover
      label={label}
      width={200}
      align="end"
      trigger={({ toggle, open, id }) => (
        <span
          onClick={(e) => {
            e.stopPropagation();
            toggle();
          }}
          aria-haspopup="menu"
          aria-expanded={open}
          aria-controls={open ? id : undefined}
          aria-label={label}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              e.stopPropagation();
              toggle();
            }
          }}
          className="inline-flex"
        >
          {trigger}
        </span>
      )}
    >
      {(close) => (
        <ul role="menu" className="-m-3 py-1">
          {items.map((it) => (
            <li key={it.label} role="none">
              {it.separatorBefore && <div className="my-1 border-t border-gray-200" />}
              <button
                role="menuitem"
                type="button"
                disabled={it.disabled}
                onClick={(e) => {
                  e.stopPropagation();
                  close();
                  it.onSelect();
                }}
                className={cn(
                  "flex h-8 w-full items-center gap-2 px-3 text-left text-[13px] hover:bg-gray-100 disabled:text-gray-400",
                  it.danger ? "text-danger-ink" : "text-gray-900",
                )}
              >
                <span className="inline-flex size-4 items-center justify-center text-gray-600" aria-hidden="true">
                  {it.icon}
                </span>
                {it.label}
              </button>
            </li>
          ))}
        </ul>
      )}
    </Popover>
  );
}
