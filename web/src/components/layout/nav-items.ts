import {
  BookOpen,
  Building2,
  Copy,
  FlaskConical,
  Layers,
  LayoutDashboard,
  Plug,
  ScrollText,
  SlidersHorizontal,
  Upload,
  UserPlus,
  Users,
  Activity,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  exact?: boolean;
}

export const OPERATION_NAV: NavItem[] = [
  { href: "/empresas", label: "Empresas", icon: Building2, exact: true },
  { href: "/empresas/nova", label: "Cadastro individual", icon: UserPlus, exact: true },
  { href: "/importar", label: "Importar planilha", icon: Upload },
  { href: "/duplicidades", label: "Duplicidades", icon: Copy },
];

export const ADMIN_NAV: NavItem[] = [
  { href: "/admin", label: "Visão geral", icon: LayoutDashboard, exact: true },
  { href: "/admin/conhecimento", label: "Conhecimento", icon: BookOpen },
  { href: "/admin/cases", label: "Cases", icon: Layers },
  { href: "/admin/qualificacao", label: "Qualificação", icon: SlidersHorizontal },
  { href: "/admin/laboratorio", label: "Laboratório", icon: FlaskConical },
  { href: "/admin/processamento", label: "Processamento", icon: Activity },
  { href: "/admin/integracoes", label: "Integrações", icon: Plug },
  { href: "/admin/usuarios", label: "Usuários", icon: Users },
  { href: "/admin/auditoria", label: "Auditoria", icon: ScrollText },
];
