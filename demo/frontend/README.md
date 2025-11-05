# MOYAN Demo Frontend (React)

基于 React + TypeScript + Vite 构建的现代化前端应用，替代原有的单页 HTML 架构。

## 特性

- ⚡️ **Vite** - 快速的构建工具
- ⚛️ **React 18** - 现代化的 React 特性
- 📘 **TypeScript** - 类型安全
- 🎨 **Tailwind CSS** - 实用优先的 CSS 框架
- 🎭 **Framer Motion** - 流畅的动画效果
- 📊 **Sigma** - 交互式图谱可视化
- 🗄️ **Zustand** - 轻量级状态管理
- 🔄 **SSE** - 服务器发送事件支持

## 项目结构

```
src/
├── components/          # React 组件
│   ├── Layout/         # 布局组件
│   ├── VideoUploader/  # 视频上传
│   ├── ProcessingStatus/ # 处理进度
│   ├── KnowledgeGraph/ # 知识图谱
│   ├── AgentChat/      # Agent 对话
│   └── PerformancePanel/ # 性能分析
├── stores/             # Zustand 状态管理
├── services/           # API 服务
├── types/              # TypeScript 类型定义
├── hooks/              # 自定义 Hooks
├── utils/              # 工具函数
├── App.tsx             # 主应用组件
├── main.tsx            # 应用入口
└── index.css           # 全局样式
```

## 主要组件

### 1. VideoUploader
- 支持 URL 视频地址上传
- 支持本地文件上传
- 表单验证和错误处理
- 加载状态显示

### 2. ProcessingStatus
- 实时进度条
- 步骤时间线可视化
- 实时日志滚动显示
- 性能指标统计

### 3. KnowledgeGraph
- 交互式图谱可视化 (Sigma)
- 静态统计模式
- 节点/边动画效果
- 性能优化渲染

### 4. AgentChat
- 实时聊天界面
- 流式响应支持
- 消息历史记录
- 加载状态指示

### 5. PerformancePanel (新增)
- 总耗时统计
- 各步骤耗时分布
- 内存使用情况
- 性能报告导出

## 性能优化

1. **代码分割** - Vite 自动代码分割
2. **懒加载** - 组件按需加载
3. **Memoization** - React.memo 和 useMemo
4. **虚拟滚动** - 大列表性能优化
5. **事件优化** - 防抖和节流
6. **Bundle 分析** - 手动分包优化

## 开发

```bash
# 安装依赖
npm install

# 启动开发服务器
npm run dev

# 构建生产版本
npm run build

# 预览生产版本
npm run preview

# 代码检查
npm run lint
```

## 与后端集成

前端通过 `/api/*` 代理到后端服务 (http://127.0.0.1:8001)，包括：

- `POST /api/video_jobs` - 创建视频处理任务
- `POST /api/video_jobs/upload` - 上传视频文件
- `GET /api/video_jobs/:id/status` - 获取任务状态
- `GET /api/video_jobs/:id/events` - SSE 事件流
- `GET /api/video_jobs/:id/graph` - 获取图谱数据
- `POST /api/chat` - 发送聊天消息
- `POST /api/chat/stream` - 流式聊天响应

## 架构优势

相比原有的单页 HTML：

1. **可维护性** - 模块化组件，职责分离
2. **可扩展性** - 易于添加新功能
3. **类型安全** - TypeScript 编译时检查
4. **开发体验** - 热更新、ESLint、Prettier
5. **性能** - 现代化打包优化
6. **可测试性** - 单元测试支持
7. **现代化** - 使用最新的 React 特性

## 许可证

MIT
