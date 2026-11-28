import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        // Keep the vendor libraries in their own chunks so the editor code stays small and cacheable.
        manualChunks: {
          xyflow: ['@xyflow/react'],
          recharts: ['recharts'],
        },
      },
    },
  },
  // `ws: true` forwards the live stream's WebSocket (/api/live) as well as plain requests.
  server: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true, ws: true },
    },
  },
  preview: {
    port: 5173,
    proxy: {
      '/api': { target: 'http://localhost:8000', changeOrigin: true, ws: true },
    },
  },
});
