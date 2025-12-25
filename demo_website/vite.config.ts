import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"
import path from "path"
import { fileURLToPath } from "url"

const __dirname = path.dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  // 明确指定根目录，防止Vite监听父目录
  root: __dirname,
  
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "src")
    }
  },
  server: {
    port: 5173,
    proxy: {
      // Memorization Agent API (video ingest)
      '/api/ingest': {
        target: 'http://localhost:8081',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      },
      '/api/media': {
        target: 'http://localhost:8081',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      },
      // Memory API (graph queries, search, etc.)
      '/api/graph': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      },
      '/api/search': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      },
      '/api/speech_search': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      },
      '/api/object_search': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      },
      '/api/health': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, '')
      }
    },
    watch: {
      // 激进策略：使用轮询模式避免inotify文件描述符耗尽
      // 这是解决EMFILE错误的最后手段 - 轮询模式不使用inotify，因此不会耗尽文件描述符
      usePolling: true,
      // 轮询间隔（毫秒）- 增加间隔减少CPU使用，但保证文件变化能被检测到
      interval: 2000,
      binaryInterval: 3000,
      // 排除所有不需要监听的内容
      ignored: [
        // 排除所有node_modules（包括父目录的）
        "**/node_modules/**",
        // 排除所有.git目录
        "**/.git/**",
        // 排除构建输出
        "**/dist/**",
        "**/build/**",
        "**/.vite/**",
        // 排除测试和缓存
        "**/coverage/**",
        "**/__pycache__/**",
        "**/.pytest_cache/**",
        // 排除日志和锁文件
        "**/*.log",
        "**/uv.lock",
        "**/package-lock.json",
        "**/yarn.lock",
        "**/pnpm-lock.yaml",
        // 排除父目录的所有内容（使用相对路径glob模式）
        "../**"
      ]
    }
  }
})
