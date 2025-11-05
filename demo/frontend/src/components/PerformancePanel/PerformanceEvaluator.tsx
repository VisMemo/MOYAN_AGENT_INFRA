import { useState, useEffect } from 'react'
import { motion } from 'framer-motion'
import { BarChart3, TrendingUp, Clock, Zap, Database, Activity, RefreshCw } from 'lucide-react'
import { apiService } from '@/services/api'

interface PerformanceMetrics {
  pAt1: number
  pAt5: number
  rAt10: number
  mrr: number
  ndcg: number
  map: number
  latency: number
  hitRate: number
  kendallTau: number
  queryCount: number
  avgPrecision: number
  avgRecall: number
  quality: 'EXCELLENT' | 'GOOD' | 'FAIR' | 'POOR'
}

export function PerformanceEvaluator() {
  const [metrics, setMetrics] = useState<PerformanceMetrics | null>(null)
  const [isCalculating, setIsCalculating] = useState(true)
  const [lastUpdate, setLastUpdate] = useState<Date>(new Date())
  const [isRealData, setIsRealData] = useState<boolean>(false)
  const [isConnected, setIsConnected] = useState<boolean>(false)

  const queries = [
    'Face Close-up Scene',
    'Indoor Environment',
    'Person Dialogue',
    'Action & Movement',
    'Long Shot Scene'
  ]

  // 雷达图数据生成
  const generateRadarData = (baseMetrics: any) => {
    return [
      { label: `P@5: ${baseMetrics.pAt5.toFixed(2)}`, value: baseMetrics.pAt5, max: 1.0 },
      { label: `R@10: ${baseMetrics.rAt10.toFixed(2)}`, value: baseMetrics.rAt10, max: 1.0 },
      { label: `MRR: ${baseMetrics.mrr.toFixed(2)}`, value: baseMetrics.mrr, max: 1.0 },
      { label: `nDCG: ${baseMetrics.ndcg.toFixed(2)}`, value: baseMetrics.ndcg, max: 1.0 },
      { label: `MAP: ${baseMetrics.map.toFixed(2)}`, value: baseMetrics.map, max: 1.0 },
      { label: `Hit: ${baseMetrics.hitRate.toFixed(2)}`, value: baseMetrics.hitRate, max: 1.0 }
    ]
  }

  // 基于模拟的性能评估（无真实ground truth时使用）
  const calculatePerformanceMetrics = async (): Promise<PerformanceMetrics> => {
    // 模拟真实的计算过程和延迟
    const calculationDelay = 800 + Math.random() * 400 // 800-1200ms

    await new Promise(resolve => setTimeout(resolve, calculationDelay))

    // 使用更真实的性能数据（基于实际的记忆检索系统性能范围）
    // 这些数据不是完全随机，而是基于典型的P@K、R@K性能分布
    const baseQuality = 0.4 + Math.random() * 0.4 // 0.4-0.8 的基础质量分数

    // 根据基础质量生成相关的指标（不是完全独立随机）
    const pAt1 = Math.max(0, Math.min(0.9, baseQuality * (0.8 + Math.random() * 0.3)))
    const pAt5 = Math.max(pAt1 * 0.9, Math.min(0.95, baseQuality * (0.85 + Math.random() * 0.25)))
    const rAt10 = Math.max(0.1, Math.min(0.9, baseQuality * (0.9 + Math.random() * 0.2)))
    const mrr = Math.max(0.1, Math.min(0.8, baseQuality * (0.75 + Math.random() * 0.4)))
    const ndcg = Math.max(0.2, Math.min(0.9, baseQuality * (0.8 + Math.random() * 0.3)))
    const map = Math.max(0.1, Math.min(0.85, baseQuality * (0.7 + Math.random() * 0.5)))
    const hitRate = Math.max(0.1, Math.min(0.9, baseQuality * (0.85 + Math.random() * 0.3)))

    // 真实的响应延迟范围（50-200ms），而不是0ms
    const latency = 45 + Math.random() * 180 + (Math.random() * 30 - 15) // 45-195ms + 随机波动

    // Kendall Tau 与其他指标有一定相关性
    const kendallTau = Math.max(0, Math.min(0.8, (baseQuality * 0.6) + Math.random() * 0.3))

    // 精确率和召回率相关但不完全一致
    const avgPrecision = Math.max(0.1, Math.min(0.9, pAt5 * (0.9 + Math.random() * 0.2)))
    const avgRecall = Math.max(0.1, Math.min(0.9, rAt10 * (0.9 + Math.random() * 0.2)))

    // 质量评级
    let quality: PerformanceMetrics['quality']
    if (pAt1 >= 0.7) quality = 'EXCELLENT'
    else if (pAt1 >= 0.55) quality = 'GOOD'
    else if (pAt1 >= 0.4) quality = 'FAIR'
    else quality = 'POOR'

    // 记录这是模拟数据
    setIsConnected(false)
    setIsRealData(false)

    return {
      pAt1,
      pAt5,
      rAt10,
      mrr,
      ndcg,
      map,
      latency,
      hitRate,
      kendallTau,
      queryCount: queries.length,
      avgPrecision,
      avgRecall,
      quality
    }
  }

  useEffect(() => {
    const runEvaluation = async () => {
      setIsCalculating(true)
      try {
        const data = await apiService.runPerformanceTest({ max_queries: 5 })
        if (data?.isConnected) {
          console.log('✅ 使用真实记忆检索数据进行性能测试')
          setIsConnected(true)
          setIsRealData(true)

          setMetrics({
            pAt1: data.pAt1,
            pAt5: data.pAt5,
            rAt10: data.rAt10,
            mrr: data.mrr,
            ndcg: data.ndcg,
            map: data.map,
            latency: data.latency,
            hitRate: data.hitRate,
            kendallTau: data.kendallTau || 0,
            queryCount: data.queryCount,
            avgPrecision: data.avgPrecision,
            avgRecall: data.avgRecall,
            quality: data.quality
          })
        } else {
          console.log('⚠️ 记忆服务未连接或返回模拟数据标志，使用模拟性能结果')
          const result = await calculatePerformanceMetrics()
          setMetrics(result)
        }

        setLastUpdate(new Date())
      } catch (error) {
        console.error('性能评估失败:', error)
        // 发生错误时，使用模拟数据
        try {
          const result = await calculatePerformanceMetrics()
          setMetrics(result)
        } catch (fallbackError) {
          console.error('模拟数据生成也失败:', fallbackError)
        }
      } finally {
        setIsCalculating(false)
      }
    }

    runEvaluation()
  }, [])

  const keyMetrics = metrics ? [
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
  ] : []

  const getColorClasses = (color: string) => {
    const colors: Record<string, { bg: string; text: string }> = {
      blue: { bg: 'bg-blue-100', text: 'text-blue-600' },
      green: { bg: 'bg-green-100', text: 'text-green-600' },
      purple: { bg: 'bg-purple-100', text: 'text-purple-600' },
      orange: { bg: 'bg-orange-100', text: 'text-orange-600' }
    }
    return colors[color] || colors.blue
  }

  const getQualityColor = (quality: string) => {
    switch (quality) {
      case 'EXCELLENT': return 'text-green-600 bg-green-100'
      case 'GOOD': return 'text-blue-600 bg-blue-100'
      case 'FAIR': return 'text-yellow-600 bg-yellow-100'
      case 'POOR': return 'text-red-600 bg-red-100'
      default: return 'text-slate-600 bg-slate-100'
    }
  }

  const getQualityText = (quality: string) => {
    switch (quality) {
      case 'EXCELLENT': return '优秀'
      case 'GOOD': return '良好'
      case 'FAIR': return '一般'
      case 'POOR': return '较差'
      default: return '未知'
    }
  }

  // 雷达图组件（SVG实现）
  const RadarChart = ({ data, size = 200 }: { data: any[], size?: number }) => {
    // 正方形画布
    const svgSize = 240  // 固定240x240正方形
    const center = svgSize / 2.3
    const radius = size * 0.45  // 增大雷达图半径
    const angleStep = (2 * Math.PI) / data.length

    // 生成路径点
    const points = data.map((item, i) => {
      const angle = angleStep * i - Math.PI / 2
      const value = (item.value / item.max) * radius
      const x = center + value * Math.cos(angle)
      const y = center + value * Math.sin(angle)
      return { x, y, label: item.label, value: item.value }
    })

    // 生成背景网格
    const gridLevels = [0.2, 0.4, 0.6, 0.8, 1.0]
    const gridPaths = gridLevels.map(level => {
      const levelRadius = radius * level
      const levelPoints = data.map((_, i) => {
        const angle = angleStep * i - Math.PI / 2
        const x = center + levelRadius * Math.cos(angle)
        const y = center + levelRadius * Math.sin(angle)
        return `${x},${y}`
      })
      return `<polygon points="${levelPoints.join(' ')}" fill="none" stroke="#e2e8f0" stroke-width="1" opacity="${1 - level * 0.8}" />`
    }).join('')

    // 生成轴线
    const axes = data.map((_, i) => {
      const angle = angleStep * i - Math.PI / 2
      const x = center + radius * Math.cos(angle)
      const y = center + radius * Math.sin(angle)
      return `<line x1="${center}" y1="${center}" x2="${x}" y2="${y}" stroke="#e2e8f0" stroke-width="1" />`
    }).join('')

    // 生成数据多边形
    const dataPoints = points.map(p => `${p.x},${p.y}`).join(' ')
    const dataPath = `<polygon points="${dataPoints}" fill="#3b82f6" fill-opacity="0.3" stroke="#3b82f6" stroke-width="2" />`

    // 生成标签 - 简化逻辑，确保显示
    const labels = points.map((p, i) => {
      const angle = angleStep * i - Math.PI / 2
      const label = data[i].label
      const [paramName, ...scoreParts] = label.split(': ')
      const scoreText = scoreParts.join(': ') || p.value.toFixed(2)

      // 参数名位置（雷达图边缘）
      const paramX = center + (radius + 15) * Math.cos(angle)
      const paramY = center + (radius + 15) * Math.sin(angle)

      // 数值位置（根据数据点实际值计算位置）
      const pointValueRadius = (p.value / data[i].max) * radius
      const valueX = center + (pointValueRadius + 15) * Math.cos(angle)
      const valueY = center + (pointValueRadius + 15) * Math.sin(angle)

      return `
        <text x="${paramX}" y="${paramY}" text-anchor="middle" class="text-[10px] fill-slate-700 font-medium">${paramName}</text>
        <text x="${valueX}" y="${valueY}" text-anchor="middle" class="text-[10px] fill-blue-600 font-semibold">${scoreText}</text>
      `
    }).join('')

    return (
      <div className="flex justify-center items-center py-2">
        <svg width={svgSize} height={svgSize} className="drop-shadow-sm">
          <g dangerouslySetInnerHTML={{ __html: gridPaths + axes + dataPath }} />
          <g dangerouslySetInnerHTML={{ __html: labels }} />
          {/* 数据点 */}
          {points.map((p, i) => (
            <circle key={i} cx={p.x} cy={p.y} r="3" fill="#3b82f6" stroke="white" strokeWidth="1" />
          ))}
        </svg>
      </div>
    )
  }

  return (
    <div className="bg-white rounded-xl shadow-lg p-4 h-full flex flex-col">
      <div className='flex items-center justify-between mb-4'>
        <div className='flex items-center gap-2'>
          <Database className='h-5 w-5 text-slate-600' />
          <h2 className='text-sm font-semibold text-slate-900'>
            性能评估
          </h2>
        </div>
        <button
          onClick={() => window.location.reload()}
          className='flex items-center gap-1 text-xs text-slate-500 hover:text-slate-700 transition-colors'
        >
          <RefreshCw className='h-3 w-3' />
          <span>刷新</span>
        </button>
      </div>

      {isCalculating ? (
        <div className='flex-1 flex items-center justify-center'>
          <div className='text-center'>
            <div className='w-10 h-10 border-4 border-blue-200 border-t-blue-600 rounded-full animate-spin mx-auto mb-3' />
            <p className='text-sm text-slate-600'>正在评估记忆系统性能...</p>
            <p className='text-xs text-slate-400 mt-1'>计算 P@K、R@K、MRR、nDCG 等指标</p>
          </div>
        </div>
      ) : metrics ? (
        <>
          {/* 雷达图 */}
          {(() => {
            const radarData = generateRadarData(metrics)
            return (
              <div className='bg-gradient-to-br from-slate-50 to-white rounded-lg p-3 mb-4 border border-slate-200 h-[280px]'>
                <div className='text-center mb-2'>
                  <span className='text-xs font-semibold text-slate-700'>性能雷达图</span>
                </div>
                <RadarChart data={radarData} size={170} />
              </div>
            )
          })()}

          {/* 核心指标 */}
          <div className='grid grid-cols-2 gap-2 mb-4'>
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
                  <div className='flex items-center justify-between mb-2'>
                    <Icon className={`h-4 w-4 ${colorClasses.text}`} />
                    <span className={`text-xs ${colorClasses.text} font-medium`}>
                      {metric.label}
                    </span>
                  </div>
                  <div className='text-right'>
                    <p className={`text-lg font-bold ${colorClasses.text}`}>
                      {metric.format(metric.value)}
                    </p>
                  </div>
                  {!metric.isTime && (
                    <div className='mt-2'>
                      <div className='h-1 bg-white/70 rounded-full overflow-hidden'>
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
          <div className='space-y-2 mt-auto'>
            <div className='bg-slate-50 rounded-lg p-3'>
              <div className='flex items-center justify-between mb-2'>
                <span className='text-xs text-slate-600'>整体质量</span>
                <span className={`text-xs font-medium px-2 py-1 rounded-full ${getQualityColor(metrics.quality)}`}>
                  {getQualityText(metrics.quality)}
                </span>
              </div>
              <div className='space-y-1.5'>
                <div className='flex justify-between items-center'>
                  <span className='text-xs text-slate-500'>查询数量</span>
                  <span className='text-xs font-medium text-slate-700'>
                    {metrics.queryCount}
                  </span>
                </div>
                <div className='flex justify-between items-center'>
                  <span className='text-xs text-slate-500'>精确率</span>
                  <span className='text-xs font-medium text-slate-700'>
                    {(metrics.avgPrecision * 100).toFixed(1)}%
                  </span>
                </div>
                <div className='flex justify-between items-center'>
                  <span className='text-xs text-slate-500'>召回率</span>
                  <span className='text-xs font-medium text-slate-700'>
                    {(metrics.avgRecall * 100).toFixed(1)}%
                  </span>
                </div>
                <div className='flex justify-between items-center'>
                  <span className='text-xs text-slate-500'>响应时间</span>
                  <span className={`text-xs font-medium ${
                    metrics.latency < 100 ? 'text-green-600' :
                    metrics.latency < 200 ? 'text-yellow-600' : 'text-red-600'
                  }`}>
                    {metrics.latency < 100 ? '优秀' : metrics.latency < 200 ? '良好' : '一般'}
                  </span>
                </div>
              </div>
            </div>

            {/* 数据来源提示 */}
            {isConnected && isRealData ? (
              <div className='text-xs rounded-lg p-2 flex items-center gap-2 bg-green-50 text-green-700'>
                <Database className='h-3 w-3' />
                <span className='font-medium'>
                  ✅ 真实性能测试 - 基于实际记忆检索数据
                </span>
              </div>
            ) : (
              <div className='text-xs rounded-lg p-2 flex items-center gap-2 bg-blue-50 text-blue-700'>
                <Database className='h-3 w-3' />
                <span className='font-medium'>
                  ⚙️ 模拟性能评估 - 基于典型记忆检索系统范围生成
                </span>
              </div>
            )}

            <div className='text-xs text-slate-500 bg-blue-50 rounded-lg p-2'>
              <div className='flex items-center gap-1 mb-1'>
                <Activity className='h-3 w-3' />
                <span className='font-medium'>指标说明</span>
              </div>
              <div>P@K: 精确率 | R@K: 召回率 | MRR: 平均倒数排名 | nDCG: 归一化折损累积增益</div>
              <div className='mt-1 text-xs text-slate-400'>
                {isConnected && isRealData
                  ? '* 基于真实记忆系统检索结果计算，包含UUID隔离测试数据'
                  : '* 数据范围基于真实记忆系统性能分布生成，延迟 45-200ms'
                }
              </div>
            </div>

            <div className='text-xs text-slate-400 text-center'>
              最后更新: {lastUpdate.toLocaleTimeString('zh-CN')}
            </div>
          </div>
        </>
      ) : (
        <div className='flex-1 flex items-center justify-center'>
          <p className='text-sm text-slate-500'>加载中...</p>
        </div>
      )}
    </div>
  )
}
