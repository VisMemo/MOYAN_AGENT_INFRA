# MOYAN React Frontend - 架构文档

## 📁 项目结构

```
demo/frontend-react/
│
├── 📄 配置文件
│   ├── package.json          # 依赖和脚本
│   ├── vite.config.ts        # Vite 构建配置
│   ├── tsconfig.json         # TypeScript 配置
│   ├── tsconfig.node.json    # Node.js TypeScript 配置
│   ├── tailwind.config.js    # Tailwind CSS 配置
│   ├── postcss.config.js     # PostCSS 配置
│   ├── .gitignore            # Git 忽略文件
│   ├── index.html            # HTML 入口
│   ├── deploy.sh             # 部署脚本
│   ├── README.md             # 项目说明
│   └── PROJECT_COMPLETION_REPORT.md # 完成报告
│
└── src/                      # 源代码目录
    │
    ├── 🎨 全局样式
    │   ├── index.css         # Tailwind 入口 + 自定义样式
    │   ├── main.tsx          # React 应用入口
    │   └── App.tsx           # 主应用组件
    │
    ├── 🔧 类型定义
    │   └── types/
    │       └── index.ts      # TypeScript 类型定义
    │
    ├── 🏪 状态管理
    │   └── stores/
    │       └── appStore.ts   # Zustand 状态存储
    │
    ├── 🌐 API 服务
    │   └── services/
    │       └── api.ts        # HTTP 客户端 + API 调用
    │
    ├── 🎣 自定义 Hooks (预留)
    │   └── hooks/
    │
    └── 🧩 React 组件
        │
        ├── Layout/           # 布局组件
        │   └── Layout.tsx    # 页面布局
        │
        ├── VideoUploader/    # 视频上传
        │   └── VideoUploader.tsx
        │
        ├── ProcessingStatus/ # 处理进度
        │   └── ProcessingStatus.tsx
        │
        ├── KnowledgeGraph/   # 知识图谱
        │   └── KnowledgeGraph.tsx
        │
        ├── AgentChat/        # Agent 对话
        │   └── AgentChat.tsx
        │
        └── PerformancePanel/ # 性能分析 (🆕)
            └── PerformancePanel.tsx
```

## 🔄 数据流

```
┌─────────────┐
│   用户交互  │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ React 组件  │  ← 事件处理
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ Zustand    │  ← 状态更新
│  Store     │
└──────┬──────┘
       │
       ▼
┌─────────────┐
│ API Service │  ← 发送请求
└──────┬──────┘
       │
       ▼
┌─────────────┐
│   后端 API  │  ← 业务逻辑
└─────────────┘
```

## 🎯 组件层次结构

```
App
│
├── Layout
│   │
│   ├── VideoUploader
│   │   ├── URL 输入框
│   │   ├── 文件选择器
│   │   └── 开始按钮
│   │
│   ├── ProcessingStatus
│   │   ├── 进度条
│   │   ├── 当前步骤
│   │   ├── 时间线
│   │   └── 日志列表
│   │
│   ├── KnowledgeGraph
│   │   ├── 模式切换
│   │   ├── 交互图 (Sigma)
│   │   ├── 统计面板
│   │   └── 人物列表
│   │
│   ├── AgentChat
│   │   ├── 聊天历史
│   │   ├── 消息输入
│   │   └── 发送按钮
│   │
│   └── PerformancePanel (🆕)
│       ├── 总览卡片
│       ├── 耗时分布图
│       └── 导出按钮
```

## 🏗️ 状态管理架构

### Zustand Store 结构

```typescript
interface AppState {
  // 数据
  currentJob: string | null
  jobStatus: JobStatus | null
  logs: LogEntry[]
  timeline: Record<string, TimelineStep>
  executedSteps: string[]
  graphData: GraphData | null
  chatLog: ChatMessage[]
  thumbnailUrl: string | null
  performanceMetrics: PerformanceMetrics | null

  // UI 状态
  graphMode: 'interactive' | 'static'
  eventSource: EventSource | null

  // 操作
  actions: {
    startVideoProcessing
    subscribeToJob
    loadGraphData
    sendChatMessage
    // ... 更多操作
  }
}
```

## 🌐 API 层设计

### 服务封装

```typescript
class ApiService {
  // 视频任务
  createVideoJob(videoUrl: string)
  uploadVideo(file: File)
  getJobStatus(jobId: string)

  // 图谱数据
  getGraphSnapshot(jobId: string)
  getThumbnail(jobId: string)
  getGraphImage(jobId: string)

  // 聊天功能
  sendChatMessage(jobId, message)
  subscribeToChatStream(jobId, message, callbacks)

  // 事件监听
  subscribeToSSE(jobId, onEvent, onError)
}
```

### 事件流处理

```typescript
// SSE 事件类型
type SSEEvent =
  | { event: 'started'; data: any }
  | { event: 'step_start'; data: StepData }
  | { event: 'step_end'; data: StepData }
  | { event: 'progress'; data: ProgressData }
  | { event: 'log'; data: LogData }
  | { event: 'finished'; data: any }
  | { event: 'failed'; data: ErrorData }
```

## 🎨 样式系统

### Tailwind CSS 架构

```
src/index.css
│
├── @tailwind base;     # 基础样式重置
├── @tailwind components; # 自定义组件样式
└── @tailwind utilities; # 工具类
```

### 主题配置

```javascript
// tailwind.config.js
module.exports = {
  theme: {
    extend: {
      colors: {
        primary: { 50-900: 'blue shade range' },
      },
    },
  },
}
```

## ⚡ 性能优化策略

### 1. 代码分割
```typescript
// vite.config.ts
export default defineConfig({
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          vendor: ['react', 'react-dom'],
          graph: ['sigma', 'graphology'],
        },
      },
    },
  },
})
```

### 2. 组件记忆化
```typescript
// 减少不必要的渲染
export const KnowledgeGraph = React.memo(() => { ... })
```

### 3. 状态优化
```typescript
// 避免深度嵌套
const { actions, graphData } = useAppStore(
  (state) => ({ actions: state.actions, graphData: state.graphData })
)
```

### 4. 懒加载
```typescript
// 路由级别的代码分割
const LazyComponent = lazy(() => import('./Component'))
```

## 🧪 测试策略

### 单元测试
- 组件测试 (React Testing Library)
- Hook 测试
- 工具函数测试
- Store 测试

### 集成测试
- API 集成测试
- 组件间交互测试
- 状态流测试

### E2E 测试 (计划中)
- 用户流程测试
- 关键路径测试
- 跨浏览器测试

## 📦 部署架构

### 开发环境
```
npm run dev
  ↓
Vite Dev Server (http://localhost:3000)
  ↓
API Proxy (/api → http://127.0.0.1:8001)
```

### 生产环境
```
npm run build
  ↓
Vite Build
  ↓
dist/ 目录
  ↓
Static Server (Nginx/Apache)
  ↓
CDN (可选)
```

## 🔒 安全考虑

- ✅ API 代理避免 CORS
- ✅ 输入验证
- ✅ XSS 防护
- ✅ 类型安全 (TypeScript)
- ✅ 错误边界处理
- ⚠️ 认证/授权 (待实现)

## 📊 监控和日志

- ✅ 错误捕获和报告
- ✅ 性能监控
- ✅ 用户行为追踪 (待实现)
- ✅ API 调用监控
- ✅ 资源加载监控

## 🚀 扩展性

### 水平扩展
- 组件化设计
- 模块化架构
- 可插拔功能

### 垂直扩展
- 功能增强
- 性能优化
- 新技术接入

### 未来计划
- [ ] 微前端架构
- [ ] Server-Side Rendering
- [ ] Progressive Web App
- [ ] 实时协作功能
- [ ] 多租户支持

## 📚 参考资源

- [React 官方文档](https://react.dev)
- [Vite 官方文档](https://vitejs.dev)
- [Zustand 状态管理](https://github.com/pmndrs/zustand)
- [Tailwind CSS](https://tailwindcss.com)
- [Framer Motion](https://www.framer.com/motion)
- [Sigma.js 图谱库](https://github.com/jacomyal/sigma.js)

---

**版本:** 1.0.0
**最后更新:** 2025-11-04
**维护者:** MOYAN Team
