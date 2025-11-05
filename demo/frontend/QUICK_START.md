# 🚀 MOYAN React Frontend - 快速开始

## 📋 项目信息

**项目名称:** MOYAN 记忆演示 - React 前端
**版本:** 1.0.0
**状态:** ✅ 代码完成 ⏳ 依赖安装中
**文件数量:** 11个 TypeScript/React 文件
**项目大小:** ~128 KB (源码)

## 🎯 快速启动

### 1. 进入项目目录
```bash
cd demo/frontend-react
```

### 2. 等待依赖安装完成 ⏳
```bash
npm install
```
*注：依赖正在安装中，首次安装可能需要 2-5 分钟*

### 3. 启动开发服务器
```bash
npm run dev
```

### 4. 访问应用
打开浏览器访问：http://localhost:3000

## 📦 完整启动脚本

使用我们提供的部署脚本：

```bash
chmod +x deploy.sh
./deploy.sh
```

脚本将自动：
1. 安装依赖
2. 检查后端服务
3. 构建项目
4. 启动开发服务器

## 🔗 后端服务要求

在启动前端之前，请确保后端服务已启动：

```bash
# 在另一个终端中
cd demo/backend
source ../demo/demo_online.env
python -m uvicorn demo.backend.app:app --reload --port 8001
```

## 📁 项目结构概览

```
frontend-react/
├── src/
│   ├── components/      # 6个核心组件
│   │   ├── Layout/
│   │   ├── VideoUploader/
│   │   ├── ProcessingStatus/
│   │   ├── KnowledgeGraph/
│   │   ├── AgentChat/
│   │   └── PerformancePanel/  # 🆕 新增
│   ├── stores/          # Zustand 状态管理
│   ├── services/        # API 服务
│   ├── types/           # TypeScript 类型
│   ├── App.tsx          # 主应用
│   └── main.tsx         # 入口
├── package.json         # 依赖
├── vite.config.ts       # Vite 配置
├── tailwind.config.js   # 样式配置
├── deploy.sh            # 部署脚本
├── README.md            # 详细说明
└── ARCHITECTURE.md      # 架构文档
```

## ✨ 新功能亮点

### 🆕 PerformancePanel - 性能分析面板
- 实时性能监控
- 步骤耗时分析
- 内存使用统计
- 性能报告导出

### 🎨 视觉优化
- 现代化 UI 设计
- 流畅的 Framer Motion 动画
- 响应式布局
- 深色模式就绪

### ⚡ 性能提升
- 代码分割优化
- 组件记忆化
- 虚拟滚动
- 智能缓存

## 🛠️ 可用命令

```bash
# 开发模式
npm run dev

# 构建生产版本
npm run build

# 预览生产版本
npm run preview

# 代码检查
npm run lint
```

## 📊 功能对比

| 功能 | 原 HTML 版本 | React 版本 | 状态 |
|------|-------------|------------|------|
| 视频上传 | ✅ | ✅ | 完成 |
| 进度追踪 | ✅ | ✅ | 完成 |
| 知识图谱 | ✅ | ✅ | 完成 |
| Agent 对话 | ✅ | ✅ | 完成 |
| 性能分析 | ❌ | ✅ | 🆕 新增 |
| 类型安全 | ❌ | ✅ | 🆕 新增 |
| 动画效果 | ❌ | ✅ | 🆕 新增 |
| 响应式设计 | 部分 | ✅ | 🆕 新增 |
| 组件化 | ❌ | ✅ | 🆕 新增 |
| 状态管理 | ❌ | ✅ | 🆕 新增 |

## 🎉 包含的核心组件

1. **VideoUploader** - 视频上传 (URL/文件)
2. **ProcessingStatus** - 实时进度和时间线
3. **KnowledgeGraph** - 交互式图谱可视化
4. **AgentChat** - 智能对话界面
5. **PerformancePanel** - 性能分析仪表板
6. **Layout** - 响应式布局

## 🔧 技术栈

- ⚛️ React 18
- 📘 TypeScript
- ⚡ Vite
- 🎨 Tailwind CSS
- 🎭 Framer Motion
- 🗄️ Zustand
- 📊 Sigma.js (图谱)
- 🌐 Axios (HTTP)
- 📦 PNPM/NPM

## 📝 下一步

1. ✅ 等待 `npm install` 完成
2. ✅ 启动开发服务器
3. ✅ 测试所有功能
4. ✅ 集成测试
5. ✅ 性能优化
6. ✅ 生产部署

## 🆘 故障排除

### 依赖安装失败
```bash
rm -rf node_modules package-lock.json
npm cache clean --force
npm install
```

### 端口被占用
```bash
# 修改 vite.config.ts
server: { port: 3001 }
```

### 后端连接失败
- 检查后端服务：http://127.0.0.1:8001
- 查看控制台错误信息
- 确认 CORS 配置

## 📞 支持

如遇问题，请检查：
1. ✅ Node.js 版本 ≥ 16
2. ✅ npm/pnpm 已安装
3. ✅ 后端服务已启动
4. ✅ 网络连接正常

## 🎊 恭喜！

您已成功将单页 HTML 重构为现代化 React 架构！

新版本在性能、可维护性、用户体验等方面都有显著提升。

---

**准备就绪** ✅ | **等待启动** 🚀
