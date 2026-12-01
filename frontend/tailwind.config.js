/** Colours are CSS variables (see src/config/theme.ts + src/index.css) so light/dark and the accent switch at runtime. */
const v = (name) => `rgb(var(--${name}) / <alpha-value>)`;
const status = (n) => ({ 200: v(`${n}-soft`), 300: v(`${n}-text`), 400: v(`${n}-text`), 500: v(n), 600: v(n) });

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class", '[data-theme="dark"]'],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "-apple-system", "BlinkMacSystemFont", "SF Pro Text", "ui-sans-serif", "system-ui", "sans-serif"] },
      borderRadius: { xl: "14px", "2xl": "20px" },
      colors: {
        fg: v("fg"),
        canvas: v("canvas"),
        // legacy names kept so existing pages follow the theme
        ink: { 950: v("canvas"), 900: v("surface"), 850: v("inset"), 800: v("hover"), 700: v("line"), 600: v("line-strong") },
        zinc: { 100: v("fg"), 200: v("fg"), 300: v("fg-2"), 400: v("fg-2"), 500: v("fg-3"), 600: v("fg-3"), 700: v("line-strong"), 900: v("surface") },
        accent: { DEFAULT: v("accent"), violet: v("accent"), blue: v("accent"), soft: v("accent-soft"), fg: v("accent-fg") },
        emerald: status("success"), red: status("danger"), amber: status("warning"),
        blue: status("accent"), violet: status("accent"), sky: status("info"), cyan: status("info"), orange: status("warning"),
      },
      boxShadow: {
        card: "0 1px 2px rgb(0 0 0 / .04), 0 0 0 1px rgb(var(--line) / .6)",
        pop: "0 12px 40px rgb(0 0 0 / .18), 0 0 0 1px rgb(var(--line) / .8)",
      },
      keyframes: { fadein: { from: { opacity: 0, transform: "translateY(6px)" }, to: { opacity: 1, transform: "none" } }, shimmer: { to: { transform: "translateX(100%)" } } },
      animation: { fadein: ".3s cubic-bezier(.2,.8,.2,1) both fadein" },
    },
  },
  plugins: [],
};
