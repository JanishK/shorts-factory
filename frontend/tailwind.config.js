/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: { sans: ["Inter", "ui-sans-serif", "system-ui", "sans-serif"] },
      colors: {
        ink: { 950: "#07070a", 900: "#0d0d12", 850: "#121219", 800: "#181820", 700: "#24242f", 600: "#33333f" },
        accent: { violet: "#8b5cf6", blue: "#3b82f6" },
      },
      keyframes: { fadein: { from: { opacity: 0, transform: "translateY(4px)" }, to: { opacity: 1, transform: "none" } } },
      animation: { fadein: "fadein .25s ease-out both" },
    },
  },
  plugins: [],
};
