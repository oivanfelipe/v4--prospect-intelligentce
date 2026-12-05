"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cn } from "@/lib/utils";
import { ADMIN_NAV, OPERATION_NAV, type NavItem } from "./nav-items";

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <Link href="/empresas" className="flex items-baseline gap-1.5 rounded-sm text-white" aria-label="V4 Sales Intelligence">
      <span className="text-[17px] font-bold tracking-tight">
        <span className="text-v4-red">V4</span>
        {!compact && <span className="font-semibold"> · Sales Intelligence</span>}
      </span>
    </Link>
  );
}

function NavList({ items, onNavigate }: { items: NavItem[]; onNavigate?: () => void }) {
  const pathname = usePathname();
  return (
    <ul className="space-y-0.5">
      {items.map((item) => {
        const active = item.exact ? pathname === item.href : pathname === item.href || pathname.startsWith(`${item.href}/`);
        const Icon = item.icon;
        return (
          <li key={item.href}>
            <Link
              href={item.href}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn(
                "relative flex h-8 items-center gap-2.5 rounded-md pr-2 pl-3 text-[13px] transition-colors",
                active ? "bg-white/10 text-white" : "text-neutral-300 hover:bg-white/5 hover:text-white",
              )}
            >
              {active && <span className="absolute top-1.5 bottom-1.5 left-0 w-[3px] rounded-r-sm bg-v4-red" aria-hidden="true" />}
              <Icon className="size-4 shrink-0" aria-hidden="true" />
              {item.label}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

/** Conteúdo da navegação (usado na sidebar fixa e no drawer mobile). */
export function SidebarContent({ isAdmin, onNavigate }: { isAdmin: boolean; onNavigate?: () => void }) {
  return (
    <div className="flex h-full flex-col">
      <div className="flex h-[var(--topbar-h)] items-center px-4">
        <Brand />
      </div>
      <nav aria-label="Principal" className="flex-1 space-y-5 overflow-y-auto px-2.5 pt-2 pb-4 scroll-thin">
        <div>
          <p className="px-3 pb-1.5 text-[11.5px] font-medium text-neutral-400">Prospecção</p>
          <NavList items={OPERATION_NAV} onNavigate={onNavigate} />
        </div>
        {isAdmin && (
          <div>
            <p className="px-3 pb-1.5 text-[11.5px] font-medium text-neutral-400">Administração</p>
            <NavList items={ADMIN_NAV} onNavigate={onNavigate} />
          </div>
        )}
      </nav>
    </div>
  );
}

export function Sidebar({ isAdmin }: { isAdmin: boolean }) {
  return (
    <aside className="fixed inset-y-0 left-0 z-30 hidden w-[var(--sidebar-w)] bg-graphite lg:block">
      <SidebarContent isAdmin={isAdmin} />
    </aside>
  );
}
