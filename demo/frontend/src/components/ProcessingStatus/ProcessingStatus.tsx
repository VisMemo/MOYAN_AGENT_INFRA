import { motion, AnimatePresence } from 'framer-motion'
import { CheckCircle, Clock, Activity } from 'lucide-react'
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

export function ProcessingStatus() {
  const { currentJob, jobStatus, logs, timeline, executedSteps } = useAppStore()

  if (!currentJob) {
    return null
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-4"
    >
      <h2 className="text-base font-semibold text-slate-900 mb-3">
        处理进度
      </h2>

      <div className="space-y-4">
        <div>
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
        </div>

        <div>
          <div className="flex items-center gap-2 mb-2">
            <Activity className="h-4 w-4 text-slate-500" />
            <span className="text-xs text-slate-600">当前步骤</span>
          </div>
          <p className="text-sm font-medium text-slate-900">
            {jobStatus?.current_step
              ? stepTitles[jobStatus.current_step] || jobStatus.current_step
              : '等待开始...'}
          </p>
        </div>

        <div>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-medium text-slate-700">处理时间线</span>
            <span className="text-xs text-slate-500">
              {executedSteps.length} / 8 完成
            </span>
          </div>
          <div className="space-y-1 max-h-48 overflow-y-auto pr-1">
            <AnimatePresence>
              {Object.entries(timeline).map(([name, step]) => (
                <motion.div
                  key={name}
                  initial={{ opacity: 0, x: -20 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0 }}
                  className="flex items-start gap-2 p-2 bg-slate-50 rounded-lg"
                >
                  <div className="mt-0.5">
                    {executedSteps.includes(name) ? (
                      <CheckCircle className="h-4 w-4 text-green-500" />
                    ) : step.startedAt ? (
                      <Clock className="h-4 w-4 text-blue-500" />
                    ) : (
                      <div className="h-4 w-4 border-2 border-slate-300 rounded-full" />
                    )}
                  </div>
                  <div className="flex-1">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-medium text-slate-900">
                        {stepTitles[name] || name}
                      </span>
                      {step.duration && (
                        <span className="text-xs text-slate-500">
                          {step.duration.toFixed(2)}s
                        </span>
                      )}
                    </div>
                    {step.details && step.details.length > 0 && (
                      <ul className="mt-1 text-xs text-slate-600 space-y-0.5">
                        {step.details.slice(0, 2).map((detail, i) => (
                          <li key={i} className="flex items-center gap-1">
                            <span className="w-1 h-1 bg-slate-400 rounded-full" />
                            <span className="truncate">{detail}</span>
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        </div>

        <div>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-medium text-slate-700">实时日志</span>
            <button
              onClick={() => useAppStore.getState().actions.clearLogs()}
              className="text-xs text-slate-500 hover:text-slate-700"
            >
              清空
            </button>
          </div>
          <div className="max-h-32 overflow-y-auto space-y-1 p-2 bg-slate-50 rounded-lg font-mono text-xs">
            {logs.slice(-5).map((log, i) => (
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
          </div>
        </div>
      </div>
    </motion.div>
  )
}
