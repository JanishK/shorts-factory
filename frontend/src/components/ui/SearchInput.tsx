import { Search } from "lucide-react";
import { cn } from "../../utils/format";
export function SearchInput({ value, onChange, placeholder = "Search", className, label = "Search" }: { value: string; onChange: (v: string) => void; placeholder?: string; className?: string; label?: string }) {
  return (
    <label className={cn("relative block", className)}>
      <span className="sr-only">{label}</span>
      <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} className="input !bg-ink-800 border-transparent pl-9" />
    </label>
  );
}
