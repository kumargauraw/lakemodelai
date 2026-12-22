import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#090d16",
        surface: "#111827",
        panel: "#151e2e",
      },
    },
  },
  plugins: [],
};

export default config;
