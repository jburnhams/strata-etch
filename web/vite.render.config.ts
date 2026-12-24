import { defineConfig } from 'vite-plus'

// The picture renderer (render/render.tsx) as one self-contained Node module inside the Python package, so a server needs
// only `node`, not node_modules.
export default defineConfig({
  build: {
    ssr: 'render/render.tsx',
    // Smaller, and without the third parties' comment banners (strata-public-check refuses the email addresses in them).
    minify: true,
    outDir: '../src/etch/coded_render',
    emptyOutDir: true,
    rollupOptions: { output: { entryFileNames: 'render.mjs', codeSplitting: false } },
  },
  ssr: { noExternal: true },
  define: { 'process.env.NODE_ENV': '"production"' },
})
