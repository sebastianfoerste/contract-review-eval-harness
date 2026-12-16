import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  serverExternalPackages: ["@electric-sql/pglite", "pyodide"],
  outputFileTracingIncludes: {
    "/api/score": [
      "./src/contract_eval/**/*",
      "./data/**/*",
      "./expected/**/*",
      "./fixtures/**/*",
      "./webapp/bridge.py",
      "./webapp/vendor/pyodide/**/*",
    ],
    "/api/samples": ["./fixtures/**/*"],
  },
};

export default nextConfig;
