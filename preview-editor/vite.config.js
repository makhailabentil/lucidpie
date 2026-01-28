import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: '../static/preview-editor',
    emptyOutDir: true,
    rollupOptions: {
      output: {
        entryFileNames: 'preview.js',
        chunkFileNames: 'preview.js',
        assetFileNames: 'preview.[ext]',
        inlineDynamicImports: true,
      },
    },
  },
});
