import { useTheme } from "../../contexts/ThemeContext";

/** Theme-aware props for Recharts so every chart matches the active mode. */
export function useChartTheme() {
  const { mode, colors } = useTheme();
  const dark = mode === "dark";
  const muted = dark ? "#8e8e93" : "#86868b";
  return {
    colors,
    grid: dark ? "#2c2c2e" : "#ececf0",
    axis: { stroke: muted, fontSize: 11, tickLine: false, axisLine: false } as const,
    tooltip: {
      cursor: { stroke: muted, strokeOpacity: 0.3 },
      contentStyle: { background: dark ? "rgba(44,44,46,.92)" : "rgba(255,255,255,.92)", border: "none", borderRadius: 12, fontSize: 12, boxShadow: "0 8px 30px rgba(0,0,0,.18)", color: dark ? "#f5f5f7" : "#1d1d1f", backdropFilter: "blur(12px)" },
      labelStyle: { color: muted },
    },
  };
}
