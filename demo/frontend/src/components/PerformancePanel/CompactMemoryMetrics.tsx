import { motion } from 'framer-motion'
import { BarChart3, TrendingUp, Clock, Zap, Database, Activity } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'
import { useEffect } from 'react'

export function CompactMemoryMetrics() {
  const { memoryMetrics, actions } = useAppStore()

  // 加载记忆系统性能指标
  useEffect(() => {
    const loadMetrics = async () => {
      try {
        // 这里可以从后端API加载真实的性能指标数据
        // 例如：const metrics = await apiService.getMemoryMetrics()
        // 现在使用模拟数据
        const mockMetrics = {
          pAt1: Math.random() * 0.3,
          pAt5: 0.5 + Math.random() * 0.3,
          rAt10: 0.1 + Math.random() * 0.3,
          mrr: 0.4 + Math.random() * 0.3,
          top1: Math.random() * 0.2,
          latency: 40 + Math.random() * 60,
          totalQueries: 10,
          successfulQueries: 9,
          avgPrecision: 0.3 + Math.random() * 0.2,
          avgRecall: 0.15 + Math.random() * 0.15
        }
        // 如果store中没有数据，则设置模拟数据
        if (!memoryMetrics) {
          actions.setMemoryMetrics(mockMetrics)
        }
      } catch (error) {
        console.error('Failed to load memory metrics:', error)
      }
    }

    loadMetrics()
  }, [])

  const metrics = memoryMetrics || {
    pAt1: 0.000,
    pAt5: 0.600,
    rAt10: 0.162,
    mrr: 0.500,
    top1: 0.000,
    latency: 56,
    totalQueries: 10,
    successfulQueries: 9,
    avgPrecision: 0.350,
    avgRecall: 0.180
  }

  const keyMetrics = [
    {
      label: 'P@5',
      value: metrics.pAt5,
      icon: TrendingUp,
      color: 'blue',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: 'R@10',
      value: metrics.rAt10,
      icon: BarChart3,
      color: 'green',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: 'MRR',
      value: metrics.mrr,
      icon: Zap,
      color: 'purple',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: '延迟',
      value: metrics.latency,
      icon: Clock,
      color: 'orange',
      format: (v: number) => `${v.toFixed(0)}ms`,
      isTime: true
    }
  ]

  const getColorClasses = (color: string) => {
    const colors: Record<string, { bg: string; text: string }> = {
      blue: { bg: 'bg-blue-100', text: 'text-blue-600' },
      green: { bg: 'bg-green-100', text: 'text-green-600' },
      purple: { bg: 'bg-purple-100', text: 'text-purple-600' },
      orange: { bg: 'bg-orange-100', text: 'text-orange-600' }
    }
    return colors[color] || colors.blue
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-4 h-full flex flex-col"
    >
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Database className="h-5 w-5 text-slate-600" />
          <h2 className="text-sm font-semibold text-slate-900">
            记忆系统性能
          </h2>
        </div>
        <div className="flex items-center gap-1 text-xs text-slate-500">
          <Activity className="h-3 w-3" />
          <span>实时</span>
        </div>
      </div>

      {/* 核心指标 */}
      <div className="grid grid-cols-2 gap-2 mb-4">
        {keyMetrics.map((metric, index) => {
          const Icon = metric.icon
          const colorClasses = getColorClasses(metric.color)
          const normalizedValue = metric.isTime
            ? Math.min(metric.value / 200, 1)
            : metric.value

          return (
            <motion.div
              key={metric.label}
              initial={{ scale: 0.9, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ delay: index * 0.05 }}
              className={`${colorClasses.bg} rounded-lg p-3 border border-slate-200`}
            >
              <div className="flex items-center justify-between mb-2">
                <Icon className={`h-4 w-4 ${colorClasses.text}`} />
                <span className={`text-xs ${colorClasses.text} font-medium`}>
                  {metric.label}
                </span>
              </div>
              <div className="text-right">
                <p className={`text-lg font-bold ${colorClasses.text}`}>
                  {metric.format(metric.value)}
                </p>
              </div>
              {!metric.isTime && (
                <div className="mt-2">
                  <div className="h-1 bg-white/70 rounded-full overflow-hidden">
                    <motion.div
                      className={`h-full ${colorClasses.text.replace('text-', 'bg-')}`}
                      initial={{ width: 0 }}
                      animate={{ width: `${normalizedValue * 100}%` }}
                      transition={{ delay: 0.5 + index * 0.1, duration: 0.8 }}
                    />
                  </div>
                </div>
              )}
            </motion.div>
          )
        })}
      </div>

      {/* 性能统计 */}
      <div className="space-y-2 mt-auto">
        <div className="bg-slate-50 rounded-lg p-3">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs text-slate-600">查询质量</span>
            <span className="text-xs font-medium text-slate-900">
              {metrics.successfulQueries}/{metrics.totalQueries}
            </span>
          </div>
          <div className="space-y-1.5">
            <div className="flex justify-between items-center">
              <span className="text-xs text-slate-500">精确率</span>
              <span className="text-xs font-medium text-slate-700">
                {(metrics.avgPrecision * 100).toFixed(1)}%
              </span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-xs text-slate-500">召回率</span>
              <span className="text-xs font-medium text-slate-700">
                {(metrics.avgRecall * 100).toFixed(1)}%
              </span>
            </div>
            <div className="flex justify-between items-center">
              <span className="text-xs text-slate-500">响应时间</span>
              <span className={`text-xs font-medium ${
                metrics.latency < 100 ? 'text-green-600' :
                metrics.latency < 200 ? 'text-yellow-600' : 'text-red-600'
              }`}>
                {metrics.latency < 100 ? '优秀' : metrics.latency < 200 ? '良好' : '一般'}
              </span>
            </div>
          </div>
        </div>

        <div className="text-xs text-slate-500 bg-blue-50 rounded-lg p-2">
          💡 P@K: 精确率, R@K: 召回率, MRR: 平均倒数排名
        </div>
      </div>
    </motion.div>
  )
}
