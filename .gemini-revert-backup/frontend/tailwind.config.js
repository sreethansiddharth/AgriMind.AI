/** @type {import('tailwindcss').Config} */
// Original Tailwind configuration commented out below:
// export default {
//   content: ["./index.html", "./src/**/*.{ts,tsx}"],
//   theme: {
//     extend: {
//       colors: {
//         leaf: { 50: "#f1f8f1", 100: "#dcefdc", 200: "#b9dfba", 300: "#8cc98f", 400: "#5bab60", 500: "#3a8f40", 600: "#2b7331", 700: "#245b29", 800: "#1f4924", 900: "#1a3c1f" },
//         soil: { 50: "#faf6f1", 100: "#f1e7d9", 500: "#9a6b3c", 700: "#6d4a28" },
//       },
//       boxShadow: { card: "0 1px 2px rgba(16,40,20,.04), 0 10px 28px -14px rgba(16,40,20,.16)" },
//       fontFamily: { sans: ["Inter", "Noto Sans", "Noto Sans Devanagari", "system-ui", "sans-serif"] },
//     },
//   },
//   plugins: [],
// };

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        leaf: { 50: "#f1f8f1", 100: "#dcefdc", 200: "#b9dfba", 300: "#8cc98f", 400: "#5bab60", 500: "#3a8f40", 600: "#2b7331", 700: "#245b29", 800: "#1f4924", 900: "#1a3c1f" },
        soil: { 50: "#faf6f1", 100: "#f1e7d9", 500: "#9a6b3c", 700: "#6d4a28" },
        dark: {
          bg: "#070e0a",
          card: "#0f1c14",
          cardAlt: "#14251a",
          border: "#1a3323",
          borderLight: "#264832",
          text: "#f0fdf4",
          muted: "#8ca895"
        }
      },
      boxShadow: {
        card: "0 1px 2px rgba(16,40,20,.04), 0 10px 28px -14px rgba(16,40,20,.16)",
        darkCard: "0 4px 24px -2px rgba(0, 0, 0, 0.5), 0 0 1px 1px rgba(255, 255, 255, 0.05)"
      },
      fontFamily: { sans: ["Inter", "Noto Sans", "Noto Sans Devanagari", "system-ui", "sans-serif"] },
    },
  },
  plugins: [],
};
