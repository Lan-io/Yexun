import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

/**
 * three.js numbers its objects with Math.random (generateUUID). The names never leave the page, but the browser's
 * own generator does as well and leaves nothing for CodeQL to trace. Fails when a new version is written differently.
 */
const threeIds: Plugin = {
  name: "three-ids",
  transform(code, id) {
    if (!id.endsWith("/three/build/three.core.js")) return null;
    const weak = "Math.random() * 0xffffffff | 0";
    if (code.split(weak).length !== 5) throw new Error("three.js no longer makes its ids as vite.config.ts expects");
    return { code: code.replaceAll(weak, "crypto.getRandomValues( new Int32Array( 1 ) )[ 0 ]"), map: null };
  },
};

// Served by serve_cockpit_api.py at / (LAN-155). dist/ is committed; the collector never runs Node.
export default defineConfig({
  plugins: [react(), threeIds],
  // Collector and default demo: "/". For a sub-path behind a reverse proxy build with
  // AION_BASE=/aion/ (see docs/ops-cloud-demo.md); the committed dist stays at "/".
  base: process.env.AION_BASE || "/",
  build: {
    outDir: "dist",
    emptyOutDir: true,
    sourcemap: false,
    assetsInlineLimit: 0,
    // LAN-262: shared vendor, api and lib modules in one file instead of ten small ones, each a request of a first opening.
    // Pages that are loaded on their own, and three.js with the architecture page, stay apart.
    rollupOptions: {
      output: {
        manualChunks: (id) => (/\/node_modules\/(?!three\/)|\/src\/(?:lib|api)\//.test(id) ? "shared" : undefined),
      },
    },
  },
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api/qa": "http://127.0.0.1:8769",
      "/api/auth": "http://127.0.0.1:8770",
      "/api": "http://127.0.0.1:8766",
      "/export": "http://127.0.0.1:8766",
    },
  },
});
