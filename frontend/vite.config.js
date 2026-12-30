import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:7990',
      // The privacy page comes from the server, not the web app.
      '/privacy': 'http://localhost:7990',
    },
  },
  // The built page names its files without a leading /, so they come from
  // under the page's <base href> (Bookend under a URL base, like /bookend/).
  base: './',
  build: {
    outDir: '../backend/bookend/static',
    emptyOutDir: true,
  },
  test: {
    environment: 'happy-dom',
    globals: true,
    setupFiles: ['./src/test-setup.js'],
    include: ['src/**/*.test.{js,jsx}'],
    css: false,
  },
});
