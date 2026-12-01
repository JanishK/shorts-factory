import { useId } from "react";
import { motion } from "framer-motion";
import { cn } from "../../utils/format";

/** Segmented control / tabs. Controlled. */
export function Tabs<T extends string>({ tabs, value, onChange, className }: { tabs: { id: T; label: string }[]; value: T; onChange: (v: T) => void; className?: string }) {
  const uid = useId();
  return (
    <div role="tablist" className={cn("inline-flex rounded-[10px] bg-ink-800 p-0.5", className)}>
      {tabs.map((t) => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={cn("relative rounded-[8px] px-3 py-1 text-[13px] font-medium transition-colors", value === t.id ? "text-fg" : "text-zinc-400 hover:text-fg")}>
          {value === t.id && <motion.span layoutId={uid} className="absolute inset-0 rounded-[8px] bg-ink-900 shadow-sm" transition={{ type: "spring", stiffness: 500, damping: 40 }} />}
          <span className="relative">{t.label}</span>
        </button>
      ))}
    </div>
  );
}
