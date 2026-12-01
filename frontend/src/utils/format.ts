export const fmtNum = (n: number) => (Math.abs(n) >= 1000 ? new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(n) : n.toLocaleString());
export const cn = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");
