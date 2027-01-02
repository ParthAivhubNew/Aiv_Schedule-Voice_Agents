import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { resolve } from 'node:path';

// The staff admin portal is its own page (admin.html), served for every /admin path.
const adminPortalPaths = {
  name: 'admin-portal-paths',
  configureServer(server) {
    server.middlewares.use((req, _res, next) => {
      if (/^\/admin(\/|$|\?)/.test(req.url || '')) req.url = '/admin.html';
      next();
    });
  },
};

// Embedded screens (inside a partner's page) are their own page too, served for every /embed/... path.
const embedPaths = {
  name: 'embed-paths',
  configureServer(server) {
    server.middlewares.use((req, _res, next) => {
      if (/^\/embed(\/|$|\?)/.test(req.url || '')) req.url = '/embed.html' + (req.url.includes('?') ? req.url.slice(req.url.indexOf('?')) : '');
      next();
    });
  },
};

export default defineConfig({
  plugins: [react(), adminPortalPaths, embedPaths],
  // _redesign holds design mock-ups and backup copies of old screens; their old tests are not part of the app.
  test: { exclude: ['**/node_modules/**', '**/dist/**', '_redesign/**'] },
  build: {
    rollupOptions: {
      input: {
        main: resolve(import.meta.dirname, 'index.html'),
        admin: resolve(import.meta.dirname, 'admin.html'),
        embed: resolve(import.meta.dirname, 'embed.html'),
      },
    },
  },
  server: {
    port: 5173,
    host: true,
    // The dev server answers cross-origin calls from the same places the product does: pages on this computer and the Outreach Chrome extension.
    cors: { origin: /^(https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?|chrome-extension:\/\/[a-p]{32})$/ },
    proxy: {
      '/api': {
        target: process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
        timeout: 180000,
        proxyTimeout: 180000,
      },
      '/v1': {
        target: process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
        timeout: 180000,
        proxyTimeout: 180000,
      },
      '/docs': {
        target: process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
      },
      '/redoc': {
        target: process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
      },
      '/openapi.json': {
        target: process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
      },
      '/media': {
        target: process.env.VITE_BACKEND_URL || 'http://127.0.0.1:8000',
        changeOrigin: true,
        secure: false,
      },
      '/ws': {
        target: process.env.VITE_WS_URL || 'ws://127.0.0.1:8000',
        ws: true,
        secure: false,
      },
    },
  },
});
