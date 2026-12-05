import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: ReactNode;
  title: string;
  description?: ReactNode;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 px-6 py-12 text-center", className)}>
      {icon && <div className="mb-1 text-gray-400 [&>svg]:size-8">{icon}</div>}
      <p className="text-[14px] font-medium text-gray-900">{title}</p>
      {description && <div className="max-w-md text-[13px] text-gray-700">{description}</div>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
