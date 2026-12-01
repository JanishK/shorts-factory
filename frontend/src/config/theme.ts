/** Design tokens. Values are space-separated RGB triplets so Tailwind can apply opacity. */
export type Mode = "light" | "dark";

export interface Palette {
  canvas: string; surface: string; inset: string; hover: string; line: string; "line-strong": string;
  fg: string; "fg-2": string; "fg-3": string;
  success: string; "success-text": string; "success-soft": string;
  warning: string; "warning-text": string; "warning-soft": string;
  danger: string; "danger-text": string; "danger-soft": string;
  info: string; "info-text": string; "info-soft": string;
  working: string; "working-text": string;
}

export const palettes: Record<Mode, Palette> = {
  light: {
    canvas: "245 245 247", surface: "255 255 255", inset: "245 245 247", hover: "238 238 241",
    line: "229 229 234", "line-strong": "209 209 214",
    fg: "29 29 31", "fg-2": "99 99 102", "fg-3": "134 134 139",
    success: "52 199 89", "success-text": "26 127 55", "success-soft": "52 199 89",
    warning: "255 159 10", "warning-text": "158 94 0", "warning-soft": "255 159 10",
    danger: "255 69 58", "danger-text": "200 30 30", "danger-soft": "255 69 58",
    info: "50 173 230", "info-text": "0 122 170", "info-soft": "50 173 230",
    working: "175 82 222", "working-text": "140 50 190",
  },
  dark: {
    canvas: "0 0 0", surface: "28 28 30", inset: "44 44 46", hover: "58 58 60",
    line: "56 56 58", "line-strong": "84 84 88",
    fg: "245 245 247", "fg-2": "174 174 178", "fg-3": "142 142 147",
    success: "48 209 88", "success-text": "76 217 110", "success-soft": "48 209 88",
    warning: "255 159 10", "warning-text": "255 190 70", "warning-soft": "255 159 10",
    danger: "255 69 58", "danger-text": "255 130 120", "danger-soft": "255 69 58",
    info: "100 210 255", "info-text": "120 215 255", "info-soft": "100 210 255",
    working: "191 90 242", "working-text": "209 130 255",
  },
};

export interface Accent { id: string; label: string; light: string; dark: string }
/** Accent presets. `light`/`dark` are RGB triplets; the first is the default. */
export const accents: Accent[] = [
  { id: "blue", label: "Blue", light: "0 113 227", dark: "10 132 255" },
  { id: "indigo", label: "Indigo", light: "88 86 214", dark: "94 92 230" },
  { id: "purple", label: "Purple", light: "175 82 222", dark: "191 90 242" },
  { id: "green", label: "Green", light: "36 138 61", dark: "48 209 88" },
  { id: "orange", label: "Orange", light: "201 100 0", dark: "255 159 10" },
  { id: "graphite", label: "Graphite", light: "99 99 102", dark: "174 174 178" },
];
export const defaultAccent = "blue";

/** Categorical chart colours, tuned per mode. */
export const chartColors: Record<Mode, string[]> = {
  light: ["#0071e3", "#34c759", "#ff9f0a", "#af52de", "#32ade6", "#ff453a"],
  dark: ["#0a84ff", "#30d158", "#ff9f0a", "#bf5af2", "#64d2ff", "#ff453a"],
};

export const radius = { card: "14px", control: "10px" };

export function applyTheme(mode: Mode, accentId: string) {
  const root = document.documentElement;
  const p = palettes[mode];
  for (const [k, val] of Object.entries(p)) root.style.setProperty(`--${k}`, val);
  const a = accents.find((x) => x.id === accentId) ?? accents[0];
  const rgb = mode === "dark" ? a.dark : a.light;
  root.style.setProperty("--accent", rgb);
  root.style.setProperty("--accent-soft", rgb);
  root.style.setProperty("--accent-fg", "255 255 255");
  root.dataset.theme = mode;
  root.style.colorScheme = mode;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", mode === "dark" ? "#000000" : "#f5f5f7");
}
