import type { LucideIcon } from "lucide-react";
import { BarChart3, Bot, CalendarDays, Clapperboard, LayoutDashboard, Megaphone, Palette, Settings as SettingsIcon, TrendingUp } from "lucide-react";
import type { Role } from "../types";

export interface NavItem { to: string; label: string; icon: LucideIcon; roles?: Role[]; badge?: string; breadcrumb?: string[] }
export interface NavSection { title?: string; items: NavItem[] }

/** Config-driven navigation. Edit this list to change the sidebar, breadcrumbs and command search. */
export const navigation: NavSection[] = [
  { items: [{ to: "/", label: "Overview", icon: LayoutDashboard }] },
  {
    title: "Production",
    items: [
      { to: "/trends", label: "Trend Discovery", icon: TrendingUp },
      { to: "/studio", label: "Video Studio", icon: Clapperboard },
      { to: "/calendar", label: "Content Calendar", icon: CalendarDays },
    ],
  },
  {
    title: "Growth",
    items: [
      { to: "/analytics", label: "Analytics", icon: BarChart3 },
      { to: "/marketing", label: "Marketing Centre", icon: Megaphone },
    ],
  },
  {
    title: "System",
    items: [
      { to: "/agents", label: "Agent Monitoring", icon: Bot },
      { to: "/settings", label: "Settings", icon: SettingsIcon, roles: ["owner", "editor"] },
      { to: "/design-system", label: "Design System", icon: Palette },
    ],
  },
];

export const flatNav = navigation.flatMap((s) => s.items);

/** Titles for routes that are not in the sidebar (detail pages). */
export const extraRoutes: Record<string, { title: string; parent: string }> = {
  "/runs": { title: "Run", parent: "/" },
};

export function crumbsFor(pathname: string): { label: string; to?: string }[] {
  const base = "/" + (pathname.split("/")[1] ?? "");
  const item = flatNav.find((n) => n.to === base);
  if (base === "/" || !item) return [{ label: "Overview" }];
  const trail: { label: string; to?: string }[] = [{ label: "Overview", to: "/" }];
  if (extraRoutes[base] && pathname !== base) {
    trail.push({ label: extraRoutes[base].title === "Run" ? "Runs" : extraRoutes[base].title });
    trail.push({ label: "Run #" + pathname.split("/")[2] });
    return trail;
  }
  trail.push({ label: item.label });
  return trail;
}
