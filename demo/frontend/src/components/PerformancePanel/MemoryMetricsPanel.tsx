import { motion } from 'framer-motion'
import { BarChart3, TrendingUp, Clock, Target, Zap } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'

export function MemoryMetricsPanel() {
  const { memoryMetrics } = useAppStore()

  // 模拟记忆系统性能指标数据（实际项目中应从后端获取）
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

  const metricsConfig = [
    {
      label: 'P@1',
      value: metrics.pAt1,
      icon: Target,
      color: 'blue',
      description: 'Top-1 准确率',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: 'P@5',
      value: metrics.pAt5,
      icon: TrendingUp,
      color: 'green',
      description: 'Top-5 准确率',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: 'R@10',
      value: metrics.rAt10,
      icon: BarChart3,
      color: 'purple',
      description: 'Top-10 召回率',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: 'MRR',
      value: metrics.mrr,
      icon: Zap,
      color: 'orange',
      description: '平均倒数排名',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: 'Top1',
      value: metrics.top1,
      icon: Target,
      color: 'red',
      description: '第一名命中率',
      format: (v: number) => v.toFixed(3)
    },
    {
      label: 'Latency',
      value: metrics.latency,
      icon: Clock,
      color: 'indigo',
      description: '平均延迟 (ms)',
      format: (v: number) => `${v}ms`,
      isTime: true
    }
  ]

  const getColorClasses = (color: string) => {
    const colors: Record<string, { bg: string; text: string; border: string }> = {
      blue: { bg: 'from-blue-50 to-blue-100', text: 'text-blue-600', border: 'border-blue-200' },
      green: { bg: 'from-green-50 to-green-100', text: 'text-green-600', border: 'border-green-200' },
      purple: { bg: 'from-purple-50 to-purple-100', text: 'text-purple-600', border: 'border-purple-200' },
      orange: { bg: 'from-orange-50 to-orange-100', text: 'text-orange-600', border: 'border-orange-200' },
      red: { bg: 'from-red-50 to-red-100', text: 'text-red-600', border: 'border-red-200' },
      indigo: { bg: 'from-indigo-50 to-indigo-100', text: 'text-indigo-600', border: 'border-indigo-200' }
    }
    return colors[color] || colors.blue
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-6 h-full flex flex-col"
    >
      <div className="flex items-center justify-between mb-6">
        <h2 className="text-xl font-semibold text-slate-900">
          记忆系统性能指标
        </h2>
        <div className="flex items-center gap-2 text-sm text-slate-500">
          <span>查询成功: {metrics.successfulQueries}/{metrics.totalQueries}</span>
        </div>
      </div>

      {/* 核心指标网格 */}
      <div className="grid grid-cols-2 md:grid-cols-3 gap-4 mb-6">
        {metricsConfig.map((metric, index) => {
          const Icon = metric.icon
          const colorClasses = getColorClasses(metric.color)
          const normalizedValue = metric.isTime
            ? Math.min(metric.value / 200, 1) // 将延迟归一化到 0-1 范围（200ms为基准）
            : metric.value

          return (
            <motion.div
              key={metric.label}
              initial={{ scale: 0.9, opacity: 0 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ delay: index * 0.1 }}
              className={`bg-gradient-to-br ${colorClasses.bg} p-4 rounded-lg border ${colorClasses.border}`}
            >
              <div className="flex items-center gap-3 mb-2">
                <div className={`p-2 bg-white rounded-lg shadow-sm`}>
                  <Icon className={`h-5 w-5 ${colorClasses.text}`} />
                </div>
                <div>
                  <p className={`text-sm ${colorClasses.text} font-medium`}>
                    {metric.description}
                  </p>
                </div>
              </div>
              <div className="mt-2">
                <p className={`text-3xl font-bold ${colorClasses.text}`}>
                  {metric.format(metric.value)}
                </p>
              </div>
              {/* 进度条显示（除了延迟指标） */}
              {!metric.isTime && (
                <div className="mt-3">
                  <div className="h-2 bg-white/60 rounded-full overflow-hidden">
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

      {/* 详细统计 */}
      <div className="grid grid-cols-2 gap-4 mt-auto">
        <div className="bg-slate-50 rounded-lg p-4">
          <h3 className="text-sm font-medium text-slate-700 mb-2">查询质量</h3>
          <div className="space-y-2">
            <div className="flex justify-between text-sm">
              <span className="text-slate-600">平均精确率</span>
              <span className="font-medium text-slate-900">
                {(metrics.avgPrecision * 100).toFixed(1)}%
              </span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-slate-600">平均召回率</span>
              <span className="font-medium text-slate-900">
                {(metrics.avgRecall * 100).toFixed(1)}%
              </span>
            </div>
          </div>
        </div>

        <div className="bg-slate-50 rounded-lg p-4">
          <h3 className="text-sm font-medium text-slate-700 mb-2">性能评估</h3>
          <div className="space-y-2">
            <div className="flex justify-between text-sm">
              <span className="text-slate-600">成功率</span>
              <span className="font-medium text-slate-900">
                {((metrics.successfulQueries / metrics.totalQueries) * 100).toFixed(1)}%
              </span>
            </div>
            <div className="flex justify-between text-sm">
              <span className="text-slate-600">性能等级</span>
              <span className="font-medium text-slate-900">
                {metrics.latency < 100 ? '优秀' : metrics.latency < 200 ? '良好' : '一般'}
              </span>
            </div>
          </div>
        </div>
      </div>

      {/* 提示信息 */}
      <div className="mt-4 p-3 bg-blue-50 border border-blue-200 rounded-lg">
        <p className="text-xs text-blue-700">
          💡 <strong>指标说明：</strong>
          P@K: 精确率，R@K: 召回率，MRR: 平均倒数排名，
          Latency: 平均查询延迟。综合评估记忆检索系统性能。
        </p>
      </div>
    </motion.div>
  )
}
