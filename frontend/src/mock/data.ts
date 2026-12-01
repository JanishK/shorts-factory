// MOCK DATA ONLY. Used by the Design System page to demonstrate components. Never imported by real pages.
export const revenue = ["Jun", "Jul", "Aug", "Sep", "Oct", "Nov"].map((m, i) => ({ month: m, views: [12, 19, 28, 41, 52, 74][i] * 1000, subs: [120, 210, 340, 520, 760, 1100][i], likes: [800, 1400, 2100, 3300, 4100, 6200][i] }));
export const traffic = [{ name: "Shorts feed", value: 68 }, { name: "Search", value: 14 }, { name: "Browse", value: 11 }, { name: "External", value: 7 }];
export const spark = { views: [3, 5, 4, 7, 9, 8, 12, 14], subs: [2, 2, 3, 5, 4, 6, 7, 9], watch: [9, 8, 9, 7, 8, 7, 6, 7] };
export interface Row { id: number; title: string; owner: string; status: "published" | "scheduled" | "draft" | "failed"; views: number; date: string }
export const rows: Row[] = [
  ["The Wu-Tang origin story", "Ava", "published", 48210, "2026-11-28"], ["Why the Moon is drifting away", "Noah", "published", 31877, "2026-11-27"],
  ["A town that vanished overnight", "Ava", "scheduled", 0, "2026-12-03"], ["The tallest tree on Earth", "Mia", "draft", 0, "2026-12-05"],
  ["How Tetris broke a world record", "Noah", "published", 22650, "2026-11-25"], ["The lost city of Z", "Mia", "failed", 0, "2026-11-24"],
  ["The man who ate a bicycle", "Ava", "published", 9420, "2026-11-22"], ["Inside the deepest hole ever dug", "Noah", "published", 15033, "2026-11-20"],
  ["Octopus brains, explained", "Mia", "scheduled", 0, "2026-12-07"], ["The shortest war in history", "Ava", "published", 27100, "2026-11-18"],
].map((r, i) => ({ id: i, title: r[0] as string, owner: r[1] as string, status: r[2] as Row["status"], views: r[3] as number, date: r[4] as string }));
