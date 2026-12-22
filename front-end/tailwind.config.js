// tailwind.config.js
/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./src/**/*.{js,jsx,ts,tsx}"],
  darkMode: "class",
  theme: {
    extend: {
      fontFamily: {
        sans: ["IBM Plex Sans", "system-ui", "-apple-system", "Segoe UI", "sans-serif"],
        serif: ["IBM Plex Serif", "Georgia", "serif"],
        mono: ["IBM Plex Mono", "ui-monospace", "monospace"],
      },
      colors: {
        // All backed by CSS variables — automatically flip between light & dark.
        // Opacity modifiers (e.g. bg-ink/50) work because values are raw RGB triplets.
        "royal-amethyst": "rgb(var(--primary) / <alpha-value>)",
        "on-primary":     "rgb(var(--on-primary) / <alpha-value>)",
        "midnight-plum":  "rgb(var(--surface-2) / <alpha-value>)",
        "soft-violet":    "rgb(var(--muted) / <alpha-value>)",
        "lilac-mist":     "rgb(var(--lilac) / <alpha-value>)",
        "ink":            "rgb(var(--bg) / <alpha-value>)",
        "slate":          "rgb(var(--surface) / <alpha-value>)",
        "mist":           "rgb(var(--fg) / <alpha-value>)",
        // "overlay" replaces bare `white` in border-white/N and hover:bg-white/N.
        // Dark mode → white overlays. Light mode → muted purple overlays.
        "overlay":        "rgb(var(--overlay) / <alpha-value>)",
      },
      // Coral is a fill. As text or an outline it needs the theme's readable shade.
      textColor:       { "royal-amethyst": "rgb(var(--primary-text) / <alpha-value>)" },
      borderColor:     { "royal-amethyst": "rgb(var(--primary-text) / <alpha-value>)" },
      ringColor:       { "royal-amethyst": "rgb(var(--primary-text) / <alpha-value>)" },
      boxShadowColor:  { "royal-amethyst": "rgb(var(--shadow) / <alpha-value>)" },
      boxShadow: {
        "glow-sm":  "0 2px 8px rgb(var(--shadow) / 0.25)",
        "glow":     "0 6px 20px rgb(var(--shadow) / 0.30)",
        "glow-lg":  "0 12px 36px rgb(var(--shadow) / 0.35)",
      },
    },
  },
  plugins: [],
};
