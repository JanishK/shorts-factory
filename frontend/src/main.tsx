import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { ThemeProvider } from "./contexts/ThemeContext";
import { ToastProvider } from "./contexts/ToastContext";
import { applyTheme } from "./config/theme";
import "./index.css";

// Paint tokens before first render to avoid a flash.
const stored = (() => { try { return localStorage.getItem("sf:mode"); } catch { return null; } })();
applyTheme(stored === "dark" ? "dark" : stored === "light" ? "light" : matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light", (() => { try { return localStorage.getItem("sf:accent") || "blue"; } catch { return "blue"; } })());

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <ThemeProvider>
      <ToastProvider>
        <BrowserRouter>
          <App />
        </BrowserRouter>
      </ToastProvider>
    </ThemeProvider>
  </React.StrictMode>,
);
