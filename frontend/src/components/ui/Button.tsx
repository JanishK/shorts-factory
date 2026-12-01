import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { cn } from "../../utils/format";

type Variant = "primary" | "secondary" | "ghost" | "danger";
const V: Record<Variant, string> = { primary: "btn-primary", secondary: "btn-ghost", ghost: "btn text-accent hover:bg-accent/10", danger: "btn-danger" };

export function Button({ variant = "primary", loading, icon, children, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean; icon?: ReactNode }) {
  return (
    <button {...rest} disabled={rest.disabled || loading} className={cn(V[variant], className)}>
      {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : icon}
      {children}
    </button>
  );
}
