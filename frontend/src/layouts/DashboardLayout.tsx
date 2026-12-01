import { Suspense, useEffect, useState, type ReactNode } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { Sidebar } from "../components/navigation/Sidebar";
import { Topbar } from "../components/navigation/Topbar";
import { Skeleton } from "../components/ui";

const read = () => { try { return localStorage.getItem("sf:collapsed") === "1"; } catch { return false; } };

export function PageSkeleton() {
  return (
    <div className="space-y-4" aria-busy="true">
      <Skeleton className="h-9 w-64" /><Skeleton className="h-4 w-96 max-w-full" />
      <div className="grid grid-cols-2 gap-4 pt-4 md:grid-cols-3"><Skeleton className="h-28" /><Skeleton className="h-28" /><Skeleton className="h-28" /></div>
    </div>
  );
}

export default function DashboardLayout(): ReactNode {
  const [collapsed, setCollapsed] = useState(read);
  const [drawer, setDrawer] = useState(false);
  const loc = useLocation();
  useEffect(() => { try { localStorage.setItem("sf:collapsed", collapsed ? "1" : "0"); } catch { /* ignore */ } }, [collapsed]);
  useEffect(() => setDrawer(false), [loc.pathname]);
  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[80] focus:rounded-lg focus:bg-ink-900 focus:px-3 focus:py-2">Skip to content</a>
      <aside className={`sticky top-0 hidden h-screen shrink-0 border-r border-ink-700/60 bg-ink-900/60 transition-[width] duration-300 ease-out lg:block ${collapsed ? "w-[76px]" : "w-64"}`}>
        <Sidebar collapsed={collapsed} onToggle={() => setCollapsed((c) => !c)} />
      </aside>
      <AnimatePresence>
        {drawer && (
          <div className="fixed inset-0 z-40 lg:hidden">
            <motion.div className="absolute inset-0 bg-black/40 backdrop-blur-sm" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setDrawer(false)} />
            <motion.aside initial={{ x: "-100%" }} animate={{ x: 0 }} exit={{ x: "-100%" }} transition={{ type: "spring", stiffness: 380, damping: 38 }}
              className="glass absolute inset-y-0 left-0 w-72 max-w-[85vw] overflow-y-auto pt-[env(safe-area-inset-top)] shadow-pop">
              <Sidebar collapsed={false} mobile onNavigate={() => setDrawer(false)} />
            </motion.aside>
          </div>
        )}
      </AnimatePresence>
      <div className="min-w-0 flex-1">
        <Topbar onMenu={() => setDrawer(true)} />
<<<<<<< HEAD
        <main id="main" className="mx-auto max-w-[1680px] px-4 pb-[max(3rem,env(safe-area-inset-bottom))] pt-6 sm:px-8 sm:pt-10">
=======
        <main id="main" className="mx-auto max-w-[1280px] px-4 pb-[max(3rem,env(safe-area-inset-bottom))] pt-6 sm:px-8 sm:pt-10">
>>>>>>> 453b9814911d3792acfb7e5981d7228a137cf31a
          <Suspense fallback={<PageSkeleton />}>
            <motion.div key={loc.pathname} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, ease: [0.2, 0.8, 0.2, 1] }}>
              <Outlet />
            </motion.div>
          </Suspense>
        </main>
      </div>
    </div>
  );
}
