import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";

// https://vitejs.dev/config/
// If deploying as a project page at https://<user>.github.io/AI-POWERED-MEDICAL-RECORD-DIGITIZATION/
// we need base to match the repo name for correct asset paths.
export default defineConfig(({ mode }) => ({
  base: "/AI-POWERED-MEDICAL-RECORD-DIGITIZATION/",
  server: {
    host: "::",
    port: 8080,
    proxy: {
      // Proxy API calls to local backend to avoid CORS in development
      '/api': {
        target: 'http://127.0.0.1:3001',
        changeOrigin: true,
        secure: false,
      },
      '/uploads': {
        target: 'http://127.0.0.1:3001',
        changeOrigin: true,
        secure: false,
      }
    }
  },
  plugins: [
    react(),
  // dev-only noop plugin placeholder
    mode === 'development' && {
      name: 'dev-noop-plugin',
      configureServer() {
        // noop
      }
    }
  ].filter(Boolean),
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
}));
