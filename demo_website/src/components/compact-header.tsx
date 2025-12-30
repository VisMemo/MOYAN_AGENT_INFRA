import { JobInfo } from "../lib/types"

interface CompactHeaderProps {
  job: JobInfo
  graphNodeCount: number
  graphEdgeCount: number
  isPolling: boolean
  leftDrawerOpen: boolean
  rightDrawerOpen: boolean
  onToggleLeft: () => void
  onToggleRight: () => void
}

export function CompactHeader({
  job,
  graphNodeCount,
  graphEdgeCount,
  isPolling,
  leftDrawerOpen,
  rightDrawerOpen,
  onToggleLeft,
  onToggleRight
}: CompactHeaderProps) {
  const statusColor = getStatusColor(job.status)
  const statusLabel = getStatusLabel(job.status, isPolling)

  return (
    <header className="h-[var(--header-height)] px-4 flex items-center justify-between glass-panel border-b border-white/5">
      {/* Left section - Logo and title */}
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-2">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-cyan-400 to-violet-500 flex items-center justify-center">
            <svg className="w-5 h-5 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z" />
            </svg>
          </div>
          <div>
            <h1 className="text-sm font-semibold text-white tracking-tight">Memorization Agent</h1>
            <p className="text-[10px] text-zinc-500 uppercase tracking-wider">Temporal Knowledge Graph</p>
          </div>
        </div>
      </div>

      {/* Center section - Status */}
      <div className="flex items-center gap-3">
        {graphNodeCount > 0 && (
          <div 
            className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white/5 border border-white/10"
            title="Graph Statistics"
          >
            <span className="text-xs text-zinc-400">
              <span className="text-cyan-400 font-mono font-medium">{graphNodeCount}</span> nodes
            </span>
            <span className="text-zinc-600">·</span>
            <span className="text-xs text-zinc-400">
              <span className="text-violet-400 font-mono font-medium">{graphEdgeCount}</span> edges
            </span>
          </div>
        )}
        <span
          className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium ${statusColor.bg} border ${statusColor.border} ${statusColor.text}`}
        >
          {isPolling && (
            <span className="w-1.5 h-1.5 rounded-full bg-current animate-pulse" />
          )}
          {statusLabel}
        </span>
      </div>

      {/* Right section - Drawer toggles */}
      <div className="flex items-center gap-2">
        <button
          onClick={onToggleLeft}
          title={`${leftDrawerOpen ? "关闭" : "打开"}控制面板 (⌘1)`}
          className={`btn-glass px-3 py-2 rounded-lg flex items-center gap-2 text-xs font-medium transition-all ${
            leftDrawerOpen ? "bg-white/10 border-cyan-500/30 text-cyan-400" : "text-zinc-400 hover:text-white"
          }`}
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M4 6h16M4 12h16M4 18h16" />
          </svg>
          输入
        </button>
        <button
          onClick={onToggleRight}
          title={`${rightDrawerOpen ? "关闭" : "打开"}语义面板 (⌘2)`}
          className={`btn-glass px-3 py-2 rounded-lg flex items-center gap-2 text-xs font-medium transition-all ${
            rightDrawerOpen ? "bg-white/10 border-violet-500/30 text-violet-400" : "text-zinc-400 hover:text-white"
          }`}
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M9 5H7a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2V7a2 2 0 00-2-2h-2M9 5a2 2 0 002 2h2a2 2 0 002-2M9 5a2 2 0 012-2h2a2 2 0 012 2" />
          </svg>
          语义
        </button>
        <button 
          title="帮助"
          className="btn-glass w-8 h-8 rounded-lg flex items-center justify-center text-zinc-500 hover:text-white"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M8.228 9c.549-1.165 2.03-2 3.772-2 2.21 0 4 1.343 4 3 0 1.4-1.278 2.575-3.006 2.907-.542.104-.994.54-.994 1.093m0 3h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
        </button>
      </div>
    </header>
  )
}

function getStatusColor(status: JobInfo["status"]) {
  switch (status) {
    case "running":
      return {
        bg: "bg-cyan-500/10",
        border: "border-cyan-500/30",
        text: "text-cyan-400"
      }
    case "succeeded":
      return {
        bg: "bg-emerald-500/10",
        border: "border-emerald-500/30",
        text: "text-emerald-400"
      }
    case "failed":
      return {
        bg: "bg-rose-500/10",
        border: "border-rose-500/30",
        text: "text-rose-400"
      }
    default:
      return {
        bg: "bg-zinc-500/10",
        border: "border-zinc-500/30",
        text: "text-zinc-400"
      }
  }
}

function getStatusLabel(status: JobInfo["status"], isPolling: boolean) {
  switch (status) {
    case "running":
      return isPolling ? "处理中..." : "运行中"
    case "succeeded":
      return "已完成"
    case "failed":
      return "失败"
    default:
      return "就绪"
  }
}
