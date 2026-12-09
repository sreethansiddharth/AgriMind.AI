/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        leaf: { 50: "#f1f8f1", 100: "#dcefdc", 200: "#b9dfba", 300: "#8cc98f", 400: "#5bab60", 500: "#3a8f40", 600: "#2b7331", 700: "#245b29", 800: "#1f4924", 900: "#1a3c1f" },
        soil: { 50: "#faf6f1", 100: "#f1e7d9", 500: "#9a6b3c", 700: "#6d4a28" },
      },
      boxShadow: { card: "0 1px 2px rgba(16,40,20,.04), 0 10px 28px -14px rgba(16,40,20,.16)" },
      fontFamily: { sans: ["Inter", "Noto Sans", "Noto Sans Devanagari", "system-ui", "sans-serif"], display: ["\"DM Serif Display\"", "Georgia", "serif"] },
    },
  },
  plugins: [],
};
