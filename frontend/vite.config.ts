import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { realpathSync, writeFileSync } from "node:fs";
import { join } from "node:path";

function directAcademicConnection(): Plugin {
  return {
    name: "omr-direct-academic-connection",
    apply: "build",
    writeBundle({ dir }) {
      if (!dir) throw new Error("The direct academic build needs an output directory");
      // The main shell and embedded Studio both load this public asset.
      // Keep the URL, but leave native fetch and uploads untouched on the VPS.
      writeFileSync(join(dir, "academic-connection.js"), "// This build connects directly to the Academic API." + String.fromCharCode(10));
    },
  };
}

const connection = process.env.OMR_ACADEMIC_CONNECTION ?? "relay";
if (connection !== "relay" && connection !== "direct") {
  throw new Error("OMR_ACADEMIC_CONNECTION must be relay or direct");
}

export default defineConfig({
  root: realpathSync(process.cwd()),
  plugins: [react(), ...(connection === "direct" ? [directAcademicConnection()] : [])],
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: true,
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
