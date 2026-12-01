import type { ReactNode } from "react";
import { ArrowDownRight, ArrowUpRight } from "lucide-react";
import { Area, AreaChart, ResponsiveContainer } from "recharts";
import { motion } from "framer-motion";
import { useTheme } from "../../contexts/ThemeContext";
import { cn } from "../../utils/format";

export function StatCard({ label, value, delta, compare, icon, trend, delay = 0 }: { label: string; value: ReactNode; delta?: number | null; compare?: string; icon?: ReactNode; trend?: number[]; delay?: number }) {
  const { colors } = useTheme();
  const up = (delta ?? 0) >= 0;
  const id = "sp" + label.replace(/\W/g, "");
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, delay, ease: [0.2, 0.8, 0.2, 1] }} className="card relative overflow-hidden p-4 sm:p-5">
      <div className="flex items-center justify-between text-[13px] font-medium text-zinc-400">
        <span>{label}</span>
        {icon && <span className="text-accent">{icon}</span>}
      </div>
      <div className="mt-2 text-[28px] font-semibold leading-9 tabular-nums tracking-tight text-fg sm:text-[32px]">{value}</div>
      <div className="mt-1 flex items-center gap-1.5 text-xs">
        {delta !== undefined && delta !== null && (
          <span className={cn("inline-flex items-center font-medium", up ? "text-emerald-400" : "text-red-400")}>
            {up ? <ArrowUpRight className="h-3.5 w-3.5" /> : <ArrowDownRight className="h-3.5 w-3.5" />}{Math.abs(delta)}%
          </span>
        )}
        {compare && <span className="text-zinc-500">{compare}</span>}
      </div>
      {trend && (
        <div className="pointer-events-none absolute bottom-0 right-0 h-12 w-1/3 opacity-80" aria-hidden>
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={trend.map((v, i) => ({ i, v }))} margin={{ top: 4, right: 0, left: 0, bottom: 0 }}>
              <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={colors[0]} stopOpacity={0.28} /><stop offset="1" stopColor={colors[0]} stopOpacity={0} /></linearGradient></defs>
              <Area dataKey="v" stroke={colors[0]} strokeWidth={1.5} fill={`url(#${id})`} isAnimationActive />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      )}
    </motion.div>
  );
}
