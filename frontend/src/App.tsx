import { lazy, useEffect, useState } from "react";
import { Route, Routes } from "react-router-dom";
import { useApi } from "./api";
import DashboardLayout from "./layouts/DashboardLayout";
import Login from "./pages/Login";
import Dashboard from "./pages/Dashboard";

// Routes other than the landing page are code-split.
const Trends = lazy(() => import("./pages/Trends"));
const Studio = lazy(() => import("./pages/Studio"));
const CalendarPage = lazy(() => import("./pages/Calendar"));
const Analytics = lazy(() => import("./pages/Analytics"));
const Marketing = lazy(() => import("./pages/Marketing"));
const Agents = lazy(() => import("./pages/Agents"));
const RunDetail = lazy(() => import("./pages/RunDetail"));
const Settings = lazy(() => import("./pages/Settings"));
const DesignSystem = lazy(() => import("./pages/DesignSystem"));

interface Me { auth_enabled: boolean; logged_in: boolean }

export default function App() {
  const me = useApi<Me>("/auth/me");
  const [needLogin, setNeedLogin] = useState(false);
  useEffect(() => {
    const h = () => setNeedLogin(true);
    window.addEventListener("sf:login-required", h);
    return () => window.removeEventListener("sf:login-required", h);
  }, []);
  if (needLogin || (me.data && me.data.auth_enabled && !me.data.logged_in)) {
    return <Login onDone={() => { setNeedLogin(false); me.reload(); window.location.reload(); }} />;
  }
  return (
    <Routes>
      <Route element={<DashboardLayout />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/trends" element={<Trends />} />
        <Route path="/studio" element={<Studio />} />
        <Route path="/calendar" element={<CalendarPage />} />
        <Route path="/analytics" element={<Analytics />} />
        <Route path="/marketing" element={<Marketing />} />
        <Route path="/agents" element={<Agents />} />
        <Route path="/runs/:id" element={<RunDetail />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/design-system" element={<DesignSystem />} />
      </Route>
    </Routes>
  );
}
