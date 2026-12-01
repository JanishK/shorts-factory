import { useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { useClickOutside } from "../../hooks/useClickOutside";
import { cn } from "../../utils/format";

export function Dropdown({ trigger, children, align = "right", width = "w-64", label }: { trigger: ReactNode; children: (close: () => void) => ReactNode; align?: "left" | "right"; width?: string; label: string }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useClickOutside(ref, () => setOpen(false), open);
  return (
    <div ref={ref} className="relative">
      <button aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((o) => !o)} className="flex items-center rounded-full outline-offset-2">{trigger}</button>
      <AnimatePresence>
        {open && (
          <motion.div role="menu" initial={{ opacity: 0, y: -6, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -4, scale: 0.97 }} transition={{ duration: 0.15 }}
            className={cn("glass absolute z-50 mt-2 max-w-[calc(100vw-2rem)] rounded-xl p-1.5 shadow-pop", width, align === "right" ? "right-0 origin-top-right" : "left-0 origin-top-left")}>
            {children(() => setOpen(false))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function DropdownItem({ icon, children, onClick, danger, href }: { icon?: ReactNode; children: ReactNode; onClick?: () => void; danger?: boolean; href?: string }) {
  const cls = cn("flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-left text-sm transition-colors hover:bg-ink-800", danger ? "text-red-400" : "text-fg");
  const inner = <>{icon && <span className="text-zinc-400">{icon}</span>}{children}</>;
  return href ? <a role="menuitem" href={href} target="_blank" rel="noreferrer" className={cls}>{inner}</a> : <button role="menuitem" onClick={onClick} className={cls}>{inner}</button>;
}
