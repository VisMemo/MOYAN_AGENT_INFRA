import { useState } from "react"
import { Button, Input, Progress, Chip } from "@nextui-org/react"
import { JobInfo, JobProgress, UploadResult, TimeSlice, TimeSliceEvent } from "../lib/types"
import { getDemoConfig } from "../lib/config"
import { TimeSliceTree } from "./timeslice-tree"

interface LeftDrawerProps {
  isOpen: boolean
  onClose: () => void
  // Upload state
  upload: UploadResult | null
  isUploading: boolean
  onUpload: (params: { path: string; runId?: string }) => void
  // Job state
  job: JobInfo
  isPolling: boolean
  onStartJob: () => void
  onPurge: (params: { sourceId: string; deleteOrphans?: boolean }) => void
  isPurging: boolean
  // Graph state
  isFetchingGraph: boolean
  isExpanding: boolean
  onRefreshGraph: () => void
  // Progress
  jobProgress: JobProgress | null
  // Error
  error: string
  // TimeSlice callbacks
  onSelectTimeSlice?: (ts: TimeSlice) => void
  onSelectEvent?: (event: TimeSliceEvent) => void
  onSeek?: (time: number) => void
}

export function LeftDrawer({
  isOpen,
  onClose,
  upload,
  isUploading,
  onUpload,
  job,
  isPolling,
  onStartJob,
  onPurge,
  isPurging,
  isFetchingGraph,
  isExpanding,
  onRefreshGraph,
  jobProgress,
  error,
  onSelectTimeSlice,
  onSelectEvent,
  onSeek
}: LeftDrawerProps) {
  const cfg = getDemoConfig()
  const [videoPath, setVideoPath] = useState(cfg.defaultVideoPath || "")
  const [runId, setRunId] = useState(cfg.defaultRunId || "")
  const [showLatency, setShowLatency] = useState(false)
  const [showTimeSliceTree, setShowTimeSliceTree] = useState(false)

  const sourceId = upload?.filename || runId || inferSourceId(videoPath)
  const isJobRunning = job.status === "running"
  const canPurge = sourceId.trim().length > 0 && !isPurging && !isJobRunning

  function handleSubmit() {
    if (!videoPath.trim()) return
    onUpload({ path: videoPath.trim(), runId: runId.trim() || undefined })
  }

  function handlePurge() {
    if (!canPurge) return
    onPurge({ sourceId: sourceId.trim(), deleteOrphans: true })
  }

  return (
    <>
      {/* Backdrop */}
      {isOpen && (
        <div
          className="fixed inset-0 bg-black/40 z-40 lg:hidden"
          onClick={onClose}
        />
      )}

      {/* Drawer */}
      <aside
        className={`fixed top-[var(--header-height)] bottom-[var(--timeline-height)] left-0 w-[var(--drawer-width)] z-50 glass-panel border-r border-white/5 drawer-left ${
          isOpen ? "open" : ""
        }`}
      >
        <div className="h-full flex flex-col">
          {/* Drawer header */}
          <div className="flex items-center justify-between px-4 py-3 border-b border-white/5">
            <h2 className="text-sm font-semibold text-white flex items-center gap-2">
              <svg className="w-4 h-4 text-cyan-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
              </svg>
              输入与控制
            </h2>
            <button
              onClick={onClose}
              className="lg:hidden text-zinc-500 hover:text-white p-1 rounded"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          {/* Drawer content */}
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            {/* Error display */}
            {error && (
              <div className="rounded-lg bg-rose-500/10 border border-rose-500/30 px-3 py-2">
                <p className="text-xs text-rose-300">{error}</p>
              </div>
            )}

            {/* Video Input Section */}
            <section className="space-y-3">
              <div className="flex items-center gap-2">
                <span className="text-[10px] uppercase tracking-wider text-zinc-500 font-medium">1. 视频源</span>
                {upload && (
                  <Chip size="sm" variant="flat" classNames={{ base: "bg-emerald-500/10", content: "text-emerald-400 text-[10px]" }}>
                    ✓ 已选择
                  </Chip>
                )}
              </div>
              <Input
                size="sm"
                placeholder="服务器视频路径，如 /data/video.mp4"
                aria-label="视频文件路径"
                value={videoPath}
                onChange={e => setVideoPath(e.target.value)}
                classNames={{
                  base: "bg-white/5",
                  input: "text-xs font-mono",
                  inputWrapper: "bg-white/5 border border-white/10 hover:border-white/20"
                }}
              />
              <Input
                size="sm"
                placeholder="Run ID（可选，默认从路径推断）"
                aria-label="运行ID"
                value={runId}
                onChange={e => setRunId(e.target.value)}
                classNames={{
                  base: "bg-white/5",
                  input: "text-xs font-mono",
                  inputWrapper: "bg-white/5 border border-white/10 hover:border-white/20"
                }}
              />
              <Button
                size="sm"
                className="w-full btn-glass text-xs font-medium text-white"
                isLoading={isUploading}
                onPress={handleSubmit}
              >
                {isUploading ? "选择中..." : "选择视频"}
              </Button>
            </section>

            {/* Job Control Section */}
            <section className="space-y-3 pt-3 border-t border-white/5">
              <div className="flex items-center gap-2">
                <span className="text-[10px] uppercase tracking-wider text-zinc-500 font-medium">2. 管道执行</span>
                <JobStatusBadge status={job.status} isPolling={isPolling} />
              </div>

              {upload && (
                <div className="text-xs text-zinc-400 bg-white/5 rounded-lg px-3 py-2 space-y-1">
                  <div className="flex items-center justify-between">
                    <span>Source ID:</span>
                    <span className="font-mono text-cyan-400">{sourceId}</span>
                  </div>
                  {upload.uploadId && (
                    <div className="flex items-center justify-between">
                      <span>路径:</span>
                      <span className="font-mono text-zinc-500 truncate max-w-[180px]">{upload.uploadId}</span>
                    </div>
                  )}
                </div>
              )}

              <div className="flex gap-2">
                <Button
                  size="sm"
                  className="flex-1 btn-accent text-xs"
                  isLoading={isJobRunning && isPolling}
                  isDisabled={!upload?.uploadId || isJobRunning}
                  onPress={onStartJob}
                >
                  {isJobRunning ? "运行中..." : "开始处理"}
                </Button>
                <Button
                  size="sm"
                  title="清空当前 Source 的图谱数据"
                  className="btn-glass text-rose-400 text-xs"
                  isLoading={isPurging}
                  isDisabled={!canPurge}
                  onPress={handlePurge}
                >
                  清空
                </Button>
              </div>

              {/* Job Progress */}
              {job.status === "running" && jobProgress && (
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="text-zinc-500">
                      {getCurrentStep(jobProgress) || "处理中"}
                    </span>
                    <span className="text-cyan-400 font-mono">
                      {getProgressPercent(jobProgress)}%
                    </span>
                  </div>
                  <Progress
                    size="sm"
                    value={getProgressPercent(jobProgress)}
                    classNames={{
                      base: "h-1",
                      indicator: "bg-gradient-to-r from-cyan-400 to-violet-400"
                    }}
                  />
                </div>
              )}

              {job.status === "succeeded" && (
                <Button
                  size="sm"
                  className="w-full btn-glass text-emerald-400 text-xs"
                  isLoading={isFetchingGraph}
                  onPress={onRefreshGraph}
                >
                  {isFetchingGraph ? "加载中..." : "刷新图谱"}
                </Button>
              )}

              {/* Load existing data button - shown when no job is running and there's a runId */}
              {job.status === "idle" && sourceId && (
                <Button
                  size="sm"
                  className="w-full btn-glass text-cyan-400 text-xs"
                  isLoading={isFetchingGraph}
                  onPress={onRefreshGraph}
                >
                  {isFetchingGraph ? "加载中..." : "加载现有图谱"}
                </Button>
              )}
            </section>

            {/* Latency Section (Collapsible) */}
            <section className="pt-3 border-t border-white/5">
              <button
                onClick={() => setShowLatency(!showLatency)}
                className="w-full flex items-center justify-between text-[10px] uppercase tracking-wider text-zinc-500 font-medium hover:text-zinc-300 transition-colors"
              >
                <span className="flex items-center gap-2">
                  <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  管道延迟
                </span>
                <svg
                  className={`w-3 h-3 transition-transform ${showLatency ? "rotate-180" : ""}`}
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                </svg>
              </button>

              {showLatency && jobProgress?.steps && jobProgress.steps.length > 0 && (
                <div className="mt-3 space-y-2">
                  {jobProgress.steps.map((step, idx) => (
                    <div key={`${step.name}-${idx}`} className="flex items-center justify-between text-xs">
                      <span className="text-zinc-500 truncate max-w-[200px]">{step.name}</span>
                      <span className="font-mono text-zinc-300">
                        {step.latency_ms !== null ? formatDuration(step.latency_ms) : "..."}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Graph State */}
            {isExpanding && (
              <div className="flex items-center gap-2 text-xs text-cyan-400">
                <span className="w-2 h-2 rounded-full bg-cyan-400 animate-pulse" />
                展开事件证据中...
              </div>
            )}

            {/* TimeSlice Tree Section (Collapsible) */}
            <section className="pt-3 border-t border-white/5">
              <button
                onClick={() => setShowTimeSliceTree(!showTimeSliceTree)}
                className="w-full flex items-center justify-between text-[10px] uppercase tracking-wider text-zinc-500 font-medium hover:text-zinc-300 transition-colors"
              >
                <span className="flex items-center gap-2">
                  <svg className="w-3 h-3" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  时间片层级
                </span>
                <svg
                  className={`w-3 h-3 transition-transform ${showTimeSliceTree ? "rotate-180" : ""}`}
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                </svg>
              </button>

              {showTimeSliceTree && (
                <div className="mt-3 -mx-4 border-t border-white/5" style={{ height: "300px" }}>
                  <TimeSliceTree
                    sourceId={sourceId || undefined}
                    onSelectTimeSlice={onSelectTimeSlice}
                    onSelectEvent={onSelectEvent}
                    onSeek={onSeek}
                  />
                </div>
              )}
            </section>
          </div>
        </div>
      </aside>
    </>
  )
}

function JobStatusBadge({ status, isPolling }: { status: JobInfo["status"]; isPolling: boolean }) {
  const config = {
    idle: { bg: "bg-zinc-500/10", border: "border-zinc-500/30", text: "text-zinc-400", label: "就绪" },
    running: { bg: "bg-cyan-500/10", border: "border-cyan-500/30", text: "text-cyan-400", label: isPolling ? "处理中" : "运行中" },
    succeeded: { bg: "bg-emerald-500/10", border: "border-emerald-500/30", text: "text-emerald-400", label: "完成" },
    failed: { bg: "bg-rose-500/10", border: "border-rose-500/30", text: "text-rose-400", label: "失败" }
  }[status]

  return (
    <Chip
      size="sm"
      variant="flat"
      classNames={{
        base: `${config.bg} border ${config.border}`,
        content: `${config.text} text-[10px] font-medium`
      }}
    >
      {status === "running" && <span className="w-1.5 h-1.5 rounded-full bg-current animate-pulse mr-1" />}
      {config.label}
    </Chip>
  )
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`
  return `${(ms / 60000).toFixed(1)}m`
}

function inferSourceId(videoPath: string): string {
  const p = (videoPath || "").trim()
  if (!p) return ""
  const parts = p.split("/").filter(Boolean)
  return parts[parts.length - 1] || ""
}

function getCurrentStep(progress: JobProgress): string {
  if (!progress.steps || progress.steps.length === 0) return ""
  // Find the last step that is still running (no latency_ms yet) or the last completed
  const running = progress.steps.find(s => s.status === "running")
  if (running) return running.name
  const last = progress.steps[progress.steps.length - 1]
  return last?.name || ""
}

function getProgressPercent(progress: JobProgress): number {
  if (!progress.steps_total || progress.steps_total === 0) return 0
  const completed = progress.steps.filter(s => s.latency_ms !== null).length
  return Math.round((completed / progress.steps_total) * 100)
}

