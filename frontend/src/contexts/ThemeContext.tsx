import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { applyTheme, chartColors, defaultAccent, type Mode } from "../config/theme";

export type ModePref = Mode | "system";
interface Ctx { pref: ModePref; mode: Mode; accent: string; setPref: (m: ModePref) => void; setAccent: (a: string) => void; colors: string[] }
const ThemeCtx = createContext<Ctx>(null!);

const read = (k: string): string | null => { try { return localStorage.getItem(k); } catch { return null; } };
const write = (k: string, v: string) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } };
const system = (): Mode => (window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [pref, setPrefState] = useState<ModePref>(() => (read("sf:pref") as ModePref) || "system");
  const [accent, setAccentState] = useState(() => read("sf:accent") || defaultAccent);
  const [sys, setSys] = useState<Mode>(system);
  useEffect(() => {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const h = () => setSys(mq.matches ? "dark" : "light");
    mq.addEventListener("change", h);
    return () => mq.removeEventListener("change", h);
  }, []);
  const mode: Mode = pref === "system" ? sys : pref;
  useEffect(() => { applyTheme(mode, accent); write("sf:mode", mode); }, [mode, accent]);
  const setPref = useCallback((m: ModePref) => { setPrefState(m); write("sf:pref", m); }, []);
  const setAccent = useCallback((a: string) => { setAccentState(a); write("sf:accent", a); }, []);
  const value = useMemo(() => ({ pref, mode, accent, setPref, setAccent, colors: chartColors[mode] }), [pref, mode, accent, setPref, setAccent]);
  return <ThemeCtx.Provider value={value}>{children}</ThemeCtx.Provider>;
}
export const useTheme = () => useContext(ThemeCtx);
