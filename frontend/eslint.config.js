import js from "@eslint/js";
import ts from "typescript-eslint";
import astro from "eslint-plugin-astro";
export default [
  { ignores: ["dist/**", ".astro/**", "src/api/types.generated.ts"] },
  js.configs.recommended,
  ...ts.configs.recommended,
  ...astro.configs.recommended,
  {
    rules: { "@typescript-eslint/no-explicit-any": "off" },
    languageOptions: {
      globals: {
        console: "readonly",
        document: "readonly",
        window: "readonly",
        fetch: "readonly",
        AbortSignal: "readonly",
        ResizeObserver: "readonly",
        process: "readonly",
        URL: "readonly",
        URLSearchParams: "readonly",
        Request: "readonly",
        Response: "readonly",
        Headers: "readonly",
      },
    },
  },
];
