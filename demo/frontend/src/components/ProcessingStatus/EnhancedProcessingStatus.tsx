import { motion, AnimatePresence } from 'framer-motion'
import { useEffect, useRef } from 'react'
import { CheckCircle, Clock, Activity, Zap } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'

const stepTitles: Record<string, string> = {
  probe: '探测',
  slice: '切片',
  vision: '视觉处理',
  audio: '音频处理',
  fusion: '融合',
  semantic: '语义增强',
  build_graph: '构建图谱',
  write_memory: '写入记忆',
}

const stepDescriptions: Record<string, string> = {
  probe: '分析视频基本信息',
  slice: '将视频切分成片段',
  vision: '提取视觉特征',
  audio: '提取音频特征',
  fusion: '多模态特征融合',
  semantic: '语义理解与推理',
  build_graph: '构建知识图谱',
  write_memory: '写入记忆系统',
}

export function EnhancedProcessingStatus() {
  const { currentJob, jobStatus, logs, timeline, executedSteps } = useAppStore()
  const logEndRef = useRef<HTMLDivElement | null>(null)

  // 自动滚动到底部
  useEffect(() => {
    try {
      logEndRef.current?.scrollIntoView({ behavior: 'smooth' })
    } catch {}
  }, [logs.length])

  if (!currentJob) {
    return null
  }

  const getStepStatus = (stepName: string) => {
    if (executedSteps.includes(stepName)) return 'completed'
    if (timeline[stepName]?.startedAt) return 'running'
    return 'pending'
  }

  const getStepProgress = (stepName: string) => {
    const step = timeline[stepName]
    if (!step?.startedAt) return 0
    if (executedSteps.includes(stepName)) return 100
    // 可以根据实际需要计算实时进度
    return 50
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-4 h-full flex flex-col"
    >
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-base font-semibold text-slate-900">
          Pipeline 执行流程
        </h2>
        {jobStatus?.status === 'processing' && (
          <div className="flex items-center gap-2 text-xs text-blue-600">
            <Zap className="h-3 w-3 animate-pulse" />
            <span>运行中</span>
          </div>
        )}
      </div>

      {/* 总体进度 */}
      <div className="mb-6">
        <div className="flex items-center justify-between mb-2">
          <span className="text-xs text-slate-600">总体进度</span>
          <span className="text-xs font-medium text-slate-900">
            {jobStatus?.progress || 0}%
          </span>
        </div>
        <div className="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
          <motion.div
            className="h-full bg-gradient-to-r from-blue-500 to-blue-600"
            initial={{ width: 0 }}
            animate={{ width: `${jobStatus?.progress || 0}%` }}
            transition={{ duration: 0.3 }}
          />
        </div>
        {jobStatus?.current_step && (
          <div className="mt-2 text-xs text-slate-600">
            当前: {stepTitles[jobStatus.current_step] || jobStatus.current_step}
          </div>
        )}
      </div>

      {/* Pipeline 步骤 */}
      <div className="space-y-3">
        <h3 className="text-xs font-medium text-slate-700 flex items-center gap-2">
          <Activity className="h-4 w-4" />
          执行步骤
        </h3>

        <div className="space-y-2">
          {Object.keys(stepTitles).map((stepName, index) => {
            const status = getStepStatus(stepName)
            const progress = getStepProgress(stepName)
            const isActive = jobStatus?.current_step === stepName

            return (
              <motion.div
                key={stepName}
                initial={{ opacity: 0, x: -10 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: index * 0.05 }}
                className={`relative pl-6 pr-3 py-2 rounded-lg border transition-all ${
                  status === 'completed'
                    ? 'bg-green-50 border-green-200'
                    : status === 'running'
                    ? 'bg-blue-50 border-blue-200'
                    : 'bg-slate-50 border-slate-200'
                } ${isActive ? 'ring-2 ring-blue-400' : ''}`}
              >
                {/* 连接线 */}
                {index < Object.keys(stepTitles).length - 1 && (
                  <div className="absolute left-[11px] top-[38px] w-px h-4 bg-slate-200" />
                )}

                {/* 状态图标 */}
                <div className="absolute left-0 top-1/2 -translate-y-1/2">
                  {status === 'completed' ? (
                    <div className="w-6 h-6 rounded-full bg-green-500 flex items-center justify-center">
                      <CheckCircle className="h-4 w-4 text-white" />
                    </div>
                  ) : status === 'running' ? (
                    <div className="w-6 h-6 rounded-full bg-blue-500 flex items-center justify-center">
                      <Clock className="h-3.5 w-3.5 text-white animate-spin" />
                    </div>
                  ) : (
                    <div className="w-6 h-6 rounded-full border-2 border-slate-300 bg-white" />
                  )}
                </div>

                <div className="ml-2">
                  <div className="flex items-center justify-between">
                    <span className={`text-xs font-medium ${
                      status === 'completed'
                        ? 'text-green-700'
                        : status === 'running'
                        ? 'text-blue-700'
                        : 'text-slate-600'
                    }`}>
                      {stepTitles[stepName]}
                    </span>
                    {status === 'running' && (
                      <span className="text-xs text-blue-600">{progress}%</span>
                    )}
                  </div>
                  <div className="text-xs text-slate-500 mt-0.5">
                    {stepDescriptions[stepName]}
                  </div>
                  {timeline[stepName]?.duration && (
                    <div className="text-xs text-slate-400 mt-1">
                      耗时: {timeline[stepName].duration.toFixed(2)}s
                    </div>
                  )}
                </div>

                {/* 运行时进度条 */}
                {status === 'running' && (
                  <div className="mt-2 ml-2">
                    <div className="h-1 bg-blue-200 rounded-full overflow-hidden">
                      <motion.div
                        className="h-full bg-blue-600"
                        initial={{ width: 0 }}
                        animate={{ width: `${progress}%` }}
                        transition={{ duration: 0.3 }}
                      />
                    </div>
                  </div>
                )}
              </motion.div>
            )
          })}
        </div>
      </div>

      {/* 实时日志 */}
      <div className="mt-4 flex-1 min-h-0 flex flex-col">
        <div className="flex items-center justify-between mb-2">
          <h3 className="text-xs font-medium text-slate-700">实时日志</h3>
          <button
            onClick={() => useAppStore.getState().actions.clearLogs()}
            className="text-xs text-slate-500 hover:text-slate-700"
          >
            清空
          </button>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto space-y-1 p-2 bg-slate-50 rounded-lg font-mono text-xs">
          <AnimatePresence>
            {logs.slice(-200).map((log, i) => (
              <motion.div
                key={i}
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                className="flex items-start gap-2"
              >
                <span className="text-slate-400 text-xs mt-0.5 shrink-0">
                  {log.timestamp}
                </span>
                <span
                  className={`flex-1 truncate ${
                    log.type === 'error'
                      ? 'text-red-600'
                      : log.type === 'success'
                      ? 'text-green-600'
                      : log.type === 'warning'
                      ? 'text-yellow-600'
                      : 'text-slate-700'
                  }`}
                >
                  {log.message}
                </span>
              </motion.div>
            ))}
          </AnimatePresence>
          <div ref={logEndRef} />
        </div>
      </div>
    </motion.div>
  )
}
