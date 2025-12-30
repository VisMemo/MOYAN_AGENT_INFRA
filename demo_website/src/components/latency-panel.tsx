import { Card, CardBody, CardHeader, Chip, Divider, Progress } from "@nextui-org/react"
import { useMemo } from "react"
import { JobProgress, StepLatency } from "../lib/types"

// Pipeline step order for correct visualization
const STEP_ORDER = [
  "probe",
  "slice",
  "vision",
  "audio",
  "fusion",
  "semantic_enhance",
  "build_graph",
  "write_memory",
  "report"
]

const STEP_LABELS: Record<string, string> = {
  probe: "📍 Probe",
  slice: "🎬 Slice",
  vision: "👁 Vision",
  audio: "🎤 Audio",
  fusion: "🔗 Fusion",
  semantic_enhance: "🧠 Semantic",
  build_graph: "📊 Build Graph",
  write_memory: "💾 Write Memory",
  report: "📋 Report"
}

const STEP_DESCRIPTIONS: Record<string, string> = {
  probe: "Extract video metadata (duration, fps, resolution)",
  slice: "Segment video into clips, extract keyframes",
  vision: "Face detection, object detection, scene classification, VLM captioning",
  audio: "Speech-to-text, speaker diarization, voice embeddings",
  fusion: "Face/voice clustering, entity linking, episodic nodes",
  semantic_enhance: "LLM semantic enrichment (action recognition, event tagging)",
  build_graph: "Construct VideoGraph with nodes and edges",
  write_memory: "Upsert to Qdrant vectors + Neo4j graph",
  report: "Generate summary statistics"
}

export function LatencyPanel({
  progress,
  isRunning,
  className
}: {
  progress: JobProgress | null
  isRunning: boolean
  className?: string
}) {
  // Sort steps by pipeline order
  const orderedSteps = useMemo(() => {
    if (!progress?.steps?.length) return []
    const stepMap = new Map<string, StepLatency>()
    progress.steps.forEach(s => stepMap.set(s.name, s))
    return STEP_ORDER.map(name => stepMap.get(name)).filter(Boolean) as StepLatency[]
  }, [progress?.steps])

  // Calculate total latency for percentage bars
  const totalLatency = useMemo(() => {
    return orderedSteps.reduce((sum, s) => sum + (s.latency_ms || 0), 0)
  }, [orderedSteps])

  // Find max latency for scaling
  const maxLatency = useMemo(() => {
    return Math.max(...orderedSteps.map(s => s.latency_ms || 0), 1)
  }, [orderedSteps])

  const completedSteps = orderedSteps.filter(s => s.status === "ok").length
  const totalStepsCount = progress?.steps_total || STEP_ORDER.length

  if (!progress && !isRunning) {
    return null
  }

  return (
    <Card className={`bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg ${className ?? ""}`}>
      <CardHeader className="flex items-center justify-between text-sm font-semibold text-zinc-200">
        <div className="flex items-center gap-2">
          <span>Pipeline 延迟分析</span>
          {isRunning && (
            <Chip size="sm" variant="flat" color="warning" className="animate-pulse">
              运行中
            </Chip>
          )}
          {!isRunning && progress?.run_latency_ms && (
            <Chip size="sm" variant="flat" color="success">
              {formatDuration(progress.run_latency_ms)}
            </Chip>
          )}
        </div>
        {progress?.trace_id && (
          <span className="text-[10px] text-zinc-500 font-mono">
            {progress.trace_id.slice(0, 8)}
          </span>
        )}
      </CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="space-y-4">
        {/* Overall progress */}
        {isRunning && (
          <div className="space-y-1">
            <div className="flex justify-between text-xs text-zinc-400">
              <span>进度</span>
              <span>{completedSteps} / {totalStepsCount}</span>
            </div>
            <Progress
              size="sm"
              value={(completedSteps / totalStepsCount) * 100}
              color="primary"
              className="max-w-full"
            />
          </div>
        )}

        {/* Step timeline */}
        <div className="space-y-2">
          {STEP_ORDER.map((stepName, idx) => {
            const step = orderedSteps.find(s => s.name === stepName)
            const isParallel = stepName === "vision" || stepName === "audio"
            
            return (
              <div key={stepName} className="flex items-center gap-2">
                {/* Step indicator */}
                <div 
                  className={`w-6 h-6 rounded-full flex items-center justify-center text-xs font-medium ${
                    step?.status === "ok" 
                      ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/40" 
                      : step?.status?.startsWith("retry_")
                      ? "bg-amber-500/20 text-amber-400 border border-amber-500/40"
                      : step?.status?.includes("failed")
                      ? "bg-red-500/20 text-red-400 border border-red-500/40"
                      : isRunning && idx === completedSteps
                      ? "bg-blue-500/20 text-blue-400 border border-blue-500/40 animate-pulse"
                      : "bg-zinc-800 text-zinc-500 border border-zinc-700"
                  }`}
                >
                  {idx + 1}
                </div>

                {/* Step info */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className={`text-xs font-medium ${step?.status === "ok" ? "text-zinc-200" : "text-zinc-400"}`}>
                      {STEP_LABELS[stepName] || stepName}
                    </span>
                    {isParallel && (
                      <span className="text-[10px] text-zinc-600">⇅</span>
                    )}
                    {step?.latency_ms != null && (
                      <span className="text-[10px] text-zinc-500 font-mono">
                        {formatDuration(step.latency_ms)}
                      </span>
                    )}
                    {step?.attempt != null && step.attempt > 1 && (
                      <Chip size="sm" variant="flat" color="warning" className="h-4 text-[10px]">
                        retry {step.attempt}
                      </Chip>
                    )}
                  </div>
                  
                  {/* Latency bar */}
                  {step?.latency_ms != null && totalLatency > 0 && (
                    <div className="mt-1 h-1.5 bg-zinc-800 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all duration-300 ${
                          step.status === "ok" 
                            ? "bg-gradient-to-r from-emerald-600 to-emerald-400" 
                            : step.status?.includes("failed")
                            ? "bg-gradient-to-r from-red-600 to-red-400"
                            : "bg-gradient-to-r from-amber-600 to-amber-400"
                        }`}
                        style={{ width: `${(step.latency_ms / maxLatency) * 100}%` }}
                      />
                    </div>
                  )}
                </div>

                {/* Percentage of total */}
                {step?.latency_ms != null && totalLatency > 0 && (
                  <span className="text-[10px] text-zinc-600 w-10 text-right">
                    {((step.latency_ms / totalLatency) * 100).toFixed(0)}%
                  </span>
                )}
              </div>
            )
          })}
        </div>

        {/* Summary stats */}
        {progress && !isRunning && (
          <>
            <Divider className="border-white/5" />
            <div className="grid grid-cols-3 gap-2 text-[11px]">
              {progress.build_graph?.vg_nodes != null && (
                <div className="text-center">
                  <div className="text-zinc-500">图节点</div>
                  <div className="text-zinc-200 font-medium">{progress.build_graph.vg_nodes}</div>
                </div>
              )}
              {progress.build_graph?.vg_edges != null && (
                <div className="text-center">
                  <div className="text-zinc-500">图边</div>
                  <div className="text-zinc-200 font-medium">{progress.build_graph.vg_edges}</div>
                </div>
              )}
              {progress.fusion?.episodes != null && (
                <div className="text-center">
                  <div className="text-zinc-500">片段</div>
                  <div className="text-zinc-200 font-medium">{progress.fusion.episodes}</div>
                </div>
              )}
              {progress.write_memory?.written != null && (
                <div className="text-center">
                  <div className="text-zinc-500">写入条目</div>
                  <div className="text-zinc-200 font-medium">{progress.write_memory.written}</div>
                </div>
              )}
              {progress.fusion?.face_links != null && (
                <div className="text-center">
                  <div className="text-zinc-500">人脸链接</div>
                  <div className="text-zinc-200 font-medium">{progress.fusion.face_links}</div>
                </div>
              )}
              {progress.fusion?.voice_links != null && (
                <div className="text-center">
                  <div className="text-zinc-500">语音链接</div>
                  <div className="text-zinc-200 font-medium">{progress.fusion.voice_links}</div>
                </div>
              )}
            </div>
          </>
        )}

        {/* Description tooltip helper */}
        <p className="text-[10px] text-zinc-600 mt-2">
          悬停步骤可查看说明。并行步骤 (vision/audio) 以 ⇅ 标记。
        </p>
      </CardBody>
    </Card>
  )
}

function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`
  const mins = Math.floor(ms / 60000)
  const secs = ((ms % 60000) / 1000).toFixed(0)
  return `${mins}m${secs}s`
}
