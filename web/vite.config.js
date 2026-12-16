import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// 빌드 결과는 파이썬 서버가 그대로 내보내는 darkfish/static으로 간다(exe에 포함)
export default defineConfig({
  plugins: [react()],
  base: '/static/',
  build: { outDir: '../darkfish/static', emptyOutDir: true, chunkSizeWarningLimit: 4000 },
  server: { port: 5190, proxy: { '/api': { target: 'http://127.0.0.1:8701', changeOrigin: true } } },
});
