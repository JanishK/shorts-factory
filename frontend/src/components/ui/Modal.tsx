import { useEffect, type ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { X } from "lucide-react";

export function Modal({ open, onClose, title, children, footer, wide }: { wide?: boolean; open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, [open, onClose]);
  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-[60] flex items-end justify-center p-0 sm:items-center sm:p-6" role="dialog" aria-modal="true" aria-label={title}>
          <motion.div className="absolute inset-0 bg-black/40 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onClose} />
          <motion.div className={`glass relative max-h-[88vh] w-full overflow-y-auto rounded-t-2xl p-5 shadow-pop sm:rounded-2xl sm:p-6 ${wide ? "max-w-3xl" : "max-w-md"}`} initial={{ opacity: 0, y: 24, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 16, scale: 0.97 }} transition={{ duration: 0.22, ease: [0.2, 0.8, 0.2, 1] }}>
            <div className="mb-3 flex items-start justify-between gap-4">
              <h2 className="text-lg font-semibold text-fg">{title}</h2>
              <button onClick={onClose} aria-label="Close" className="rounded-full bg-ink-800 p-1.5 text-zinc-400 hover:text-fg"><X className="h-4 w-4" /></button>
            </div>
            <div className="text-sm text-zinc-400">{children}</div>
            {footer && <div className="mt-5 flex justify-end gap-2">{footer}</div>}
          </motion.div>
        </div>
      )}
    </AnimatePresence>
  );
}
