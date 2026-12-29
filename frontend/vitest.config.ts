import { defineConfig } from "vitest/config";

export default defineConfig({
  // tsconfig says "preserve" for Next; tests that render a component need the
  // JSX compiled.
  esbuild: { jsx: "automatic" },
  test: {
    globals: true,
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"]
  },
  resolve: {
    alias: {
      "@": new URL("./src", import.meta.url).pathname
    }
  }
});
