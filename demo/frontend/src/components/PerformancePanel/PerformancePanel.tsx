import { motion } from 'framer-motion'
import { BarChart3, Clock, Database, Zap, Download, TrendingUp } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'

export function PerformancePanel() {
  const { timeline, executedSteps } = useAppStore()

  const calculateTotalTime = () => {
    let total = 0
    Object.values(timeline).forEach((step) => {
      if (step.duration) {
        total += step.duration
      }
    })
    return total
  }

  const getPerformanceData = () => {
    const totalTime = calculateTotalTime()
    const stepTimes = Object.entries(timeline)
      .filter(([, step]) => step.duration)
      .map(([name, step]) => ({
        name,
        duration: step.duration || 0,
        percentage: (step.duration! / totalTime) * 100,
      }))
      .sort((a, b) => b.duration - a.duration)

    const totalMemory = Object.values(timeline).reduce((sum, step) => {
      return sum + (step.memoryDelta || 0)
    }, 0)

    return {
      totalTime,
      stepTimes,
      totalMemory,
      completedSteps: executedSteps.length,
      totalSteps: 8,
    }
  }

  const data = getPerformanceData()

  if (executedSteps.length === 0) {
    return null
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-6"
    >
      <div className="flex items-center justify-between mb-4">
        <h2 className="text-lg font-semibold text-slate-900">
          5. 性能分析
        </h2>
        <button
          onClick={() => {
            const report = {
              timestamp: new Date().toISOString(),
              metrics: {
                totalTime: data.totalTime,
                completedSteps: data.completedSteps,
                totalMemory: data.totalMemory,
                stepTimes: data.stepTimes,
              },
            }
            const blob = new Blob([JSON.stringify(report, null, 2)], {
              type: 'application/json',
            })
            const url = URL.createObjectURL(blob)
            const a = document.createElement('a')
            a.href = url
            a.download = 'performance_report.json'
            a.click()
            URL.revokeObjectURL(url)
          }}
          className="px-4 py-2 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium transition flex items-center gap-2"
        >
          <Download className="h-4 w-4" />
          导出报告
        </button>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
        <motion.div
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          className="bg-gradient-to-br from-blue-50 to-blue-100 p-4 rounded-lg"
        >
          <div className="flex items-center gap-3">
            <div className="p-2 bg-blue-600 rounded-lg">
              <Clock className="h-5 w-5 text-white" />
            </div>
            <div>
              <p className="text-sm text-blue-600 font-medium">总耗时</p>
              <p className="text-2xl font-bold text-slate-900">
                {data.totalTime.toFixed(2)}s
              </p>
            </div>
          </div>
        </motion.div>

        <motion.div
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ delay: 0.1 }}
          className="bg-gradient-to-br from-green-50 to-green-100 p-4 rounded-lg"
        >
          <div className="flex items-center gap-3">
            <div className="p-2 bg-green-600 rounded-lg">
              <TrendingUp className="h-5 w-5 text-white" />
            </div>
            <div>
              <p className="text-sm text-green-600 font-medium">完成进度</p>
              <p className="text-2xl font-bold text-slate-900">
                {data.completedSteps}/{data.totalSteps}
              </p>
            </div>
          </div>
        </motion.div>

        <motion.div
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ delay: 0.2 }}
          className="bg-gradient-to-br from-purple-50 to-purple-100 p-4 rounded-lg"
        >
          <div className="flex items-center gap-3">
            <div className="p-2 bg-purple-600 rounded-lg">
              <Database className="h-5 w-5 text-white" />
            </div>
            <div>
              <p className="text-sm text-purple-600 font-medium">内存增量</p>
              <p className="text-2xl font-bold text-slate-900">
                {data.totalMemory.toFixed(0)}
              </p>
            </div>
          </div>
        </motion.div>

        <motion.div
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          transition={{ delay: 0.3 }}
          className="bg-gradient-to-br from-orange-50 to-orange-100 p-4 rounded-lg"
        >
          <div className="flex items-center gap-3">
            <div className="p-2 bg-orange-600 rounded-lg">
              <Zap className="h-5 w-5 text-white" />
            </div>
            <div>
              <p className="text-sm text-orange-600 font-medium">平均耗时</p>
              <p className="text-2xl font-bold text-slate-900">
                {(data.totalTime / data.completedSteps || 0).toFixed(2)}s
              </p>
            </div>
          </div>
        </motion.div>
      </div>

      <div>
        <h3 className="text-sm font-medium text-slate-700 mb-3 flex items-center gap-2">
          <BarChart3 className="h-4 w-4" />
          各步骤耗时分布
        </h3>
        <div className="space-y-3">
          {data.stepTimes.map((step, index) => (
            <div key={step.name} className="space-y-1">
              <div className="flex items-center justify-between text-sm">
                <span className="text-slate-600 font-medium">
                  {step.name}
                </span>
                <span className="text-slate-900 font-mono">
                  {step.duration.toFixed(2)}s ({step.percentage.toFixed(1)}%)
                </span>
              </div>
              <div className="h-2 bg-slate-200 rounded-full overflow-hidden">
                <motion.div
                  className="h-full bg-gradient-to-r from-blue-500 to-blue-600"
                  initial={{ width: 0 }}
                  animate={{ width: `${step.percentage}%` }}
                  transition={{ delay: index * 0.1, duration: 0.5 }}
                />
              </div>
            </div>
          ))}
        </div>
      </div>
    </motion.div>
  )
}
