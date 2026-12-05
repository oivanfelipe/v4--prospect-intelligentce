import type { ReactNode } from "react";

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-3 border-b border-gray-200 px-6 pt-5 pb-3">
      <div className="min-w-0">
        <h1 className="text-[20px] leading-7 font-semibold tracking-tight text-gray-900">{title}</h1>
        {description && <div className="mt-0.5 text-[13px] text-gray-700">{description}</div>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Section({ title, description, actions, children, className }: { title: string; description?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={className} aria-label={title}>
      <div className="mb-2 flex items-end justify-between gap-3">
        <div>
          <h3 className="text-[14px] font-semibold text-gray-900">{title}</h3>
          {description && <div className="text-[12.5px] text-muted">{description}</div>}
        </div>
        {actions}
      </div>
      {children}
    </section>
  );
}
