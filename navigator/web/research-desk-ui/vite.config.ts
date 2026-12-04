import { defineConfig } from 'vite';

export default defineConfig({
  base: '/cloud-app-assets/',
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    assetsDir: 'assets',
    sourcemap: false,
    cssCodeSplit: false,
    rollupOptions: {
      onwarn(warning, defaultHandler) {
        // This browser-only bundle does not use React Server Components. Lucide's
        // package-level directive is intentionally irrelevant in this target.
        if (warning.code === 'MODULE_LEVEL_DIRECTIVE' && warning.message.includes('use client')) return;
        defaultHandler(warning);
      },
      output: {
        entryFileNames: 'app-[hash].js',
        chunkFileNames: 'chunks/[name]-[hash].js',
        assetFileNames: (asset) => asset.name?.endsWith('.css') ? 'app-[hash].css' : 'assets/[name]-[hash][extname]',
      },
    },
  },
});
