import { defineConfig } from 'vite-plus'

// The physics baker (render/bake.ts), built beside the picture renderer so a server needs only `node`.
export default defineConfig({
  build: {
    ssr: 'render/bake.ts',
    minify: true,
    outDir: '../src/etch/coded_render',
    // The renderer is already there.
    emptyOutDir: false,
    rollupOptions: { output: { entryFileNames: 'bake.mjs', codeSplitting: false } },
  },
  ssr: { noExternal: true },
})
