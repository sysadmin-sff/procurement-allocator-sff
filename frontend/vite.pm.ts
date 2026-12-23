import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  envDir: false,
  plugins: [react()],
  build: {
    outDir: 'dist-pm',
    assetsInlineLimit: 1000000,
    rollupOptions: {
      input: 'pm.html',
      output: { entryFileNames: 'pm.js', assetFileNames: 'pm.[ext]' },
    },
  },
});
