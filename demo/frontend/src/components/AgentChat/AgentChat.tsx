import { useState, useRef, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import {
  Send,
  Bot,
  User,
  Loader2,
  Lightbulb,
  MessageSquare,
  Zap,
  Settings2,
  ChevronDown,
  ChevronUp,
  Brain,
  Search,
  BarChart3,
  NotebookPen,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  PlayCircle,
  PenTool,
} from 'lucide-react'
import { useChatStore } from '@/stores/chatStore'
import type { ChatTrace } from '@/types'

export function AgentChat() {
  const [message, setMessage] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [useFastAgent, setUseFastAgent] = useState(false)
  const [showReasoning, setShowReasoning] = useState(true)
  const [memoryDomain, setMemoryDomain] = useState('demo_domain')
  const [showSettings, setShowSettings] = useState(false)
  const [expandedTraces, setExpandedTraces] = useState<Record<string, boolean>>({})
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const { chatLog, actions, fastAgentStatus } = useChatStore()

  useEffect(() => {
    actions.loadFastAgentStatus()
  }, [])

  // 根据后端提供的默认记忆域，初始化前端记忆域，避免读写不一致
  useEffect(() => {
    const dom = (fastAgentStatus as any)?.default_memory_domain
    if (dom && (memoryDomain === 'demo_domain' || !memoryDomain)) {
      setMemoryDomain(dom)
    }
  }, [fastAgentStatus])

  const suggestedQuestions = useFastAgent
    ? [
        '视频中的场景是什么？',
        '这个产品的特点是什么？',
        '人物的表情如何？',
        '对话的内容是什么？',
        '分析一下整个视频的内容'
      ]
    : [
        '视频中提到了哪些关键概念？',
        '有哪些重要的场景和人物？',
        '视频的主要话题是什么？',
        '能否总结一下核心内容？'
      ]

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [chatLog.length])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!message.trim() || isLoading) return

    const userMessage = message.trim()
    setMessage('')
    setIsLoading(true)

    try {
      if (useFastAgent) {
        await actions.sendFastAgentMessage(userMessage, memoryDomain)
      } else {
        await actions.sendChatMessage(userMessage, { mode: 'react', showReasoning })
      }
    } catch (error) {
      console.error('发送消息失败:', error)
    } finally {
      setIsLoading(false)
      inputRef.current?.focus()
    }
  }

  const handleSuggestedQuestion = (question: string) => {
    setMessage(question)
    inputRef.current?.focus()
  }

  const formatTime = (date: Date) => {
    return new Intl.DateTimeFormat('zh-CN', {
      hour: '2-digit',
      minute: '2-digit'
    }).format(date)
  }

  const getTraceVisuals = (trace: ChatTrace) => {
    const { data, stage } = trace
    const meta = data.metadata || {}
    const phase = meta.phase

    // REACT（反思）独立处理
    if (data.type === 'thinking' && phase === 'reasoning') {
      return {
        label: '检索推理',
        icon: Brain,
        iconClass: 'text-purple-600',
        badgeClass: 'bg-purple-50 text-purple-600',
        badgeLabel: 'REACT',
      }
    }

    // THINK的子阶段处理
    if (data.type === 'thinking') {
      switch (phase) {
        case 'understand':
          return {
            label: '理解问题',
            icon: Lightbulb,
            iconClass: 'text-yellow-600',
            badgeClass: 'bg-yellow-50 text-yellow-600',
            badgeLabel: 'UNDERSTAND'
          }
        case 'strategy':
          return {
            label: '制定策略',
            icon: NotebookPen,
            iconClass: 'text-amber-600',
            badgeClass: 'bg-amber-50 text-amber-600',
            badgeLabel: 'STRATEGY'
          }
        case 'query':
          return {
            label: '生成查询',
            icon: Search,
            iconClass: 'text-blue-600',
            badgeClass: 'bg-blue-50 text-blue-600',
            badgeLabel: 'QUERY',
            details: meta.query
          }
        default:
          return {
            label: '分析',
            icon: Brain,
            iconClass: 'text-slate-600',
            badgeClass: 'bg-slate-100 text-slate-600',
            badgeLabel: 'THINK'
          }
      }
    }

    switch (data.type) {
      case 'start':
        return { label: '开始', icon: PlayCircle, iconClass: 'text-blue-600', badgeClass: 'bg-blue-50 text-blue-600', badgeLabel: 'START' }
      case 'search':
        return {
          label: '向量检索',
          icon: Search,
          iconClass: 'text-indigo-600',
          badgeClass: 'bg-indigo-50 text-indigo-600',
          badgeLabel: 'SEARCH',
          details: meta.search_type
        }
      case 'search_result':
        return {
          label: '检索结果',
          icon: BarChart3,
          iconClass: 'text-emerald-600',
          badgeClass: 'bg-emerald-50 text-emerald-600',
          badgeLabel: 'RESULT'
        }
      case 'planning':
        return {
          label: '答案规划',
          icon: NotebookPen,
          iconClass: 'text-amber-600',
          badgeClass: 'bg-amber-50 text-amber-600',
          badgeLabel: 'PLAN'
        }
      case 'executing':
        return { label: '生成回答', icon: Sparkles, iconClass: 'text-cyan-600', badgeClass: 'bg-cyan-50 text-cyan-600', badgeLabel: 'EXEC' }
      case 'complete':
        return { label: '完成', icon: CheckCircle2, iconClass: 'text-green-600', badgeClass: 'bg-green-50 text-green-600', badgeLabel: 'DONE' }
      case 'error':
        return { label: '错误', icon: AlertTriangle, iconClass: 'text-red-600', badgeClass: 'bg-red-50 text-red-600', badgeLabel: 'ERROR' }
      case 'content':
        return { label: '内容', icon: PenTool, iconClass: 'text-green-600', badgeClass: 'bg-green-50 text-green-600', badgeLabel: 'CONTENT' }
      default:
        return {
          label: stage || '阶段',
          icon: Sparkles,
          iconClass: 'text-slate-500',
          badgeClass: 'bg-slate-100 text-slate-600',
          badgeLabel: typeof data.type === 'string' ? data.type.toUpperCase() : 'STEP',
        }
    }
  }

  const renderTraceDetails = (trace: ChatTrace) => {
    const meta = trace.data.metadata || {}
    const topExamples = Array.isArray(meta.top_examples) ? meta.top_examples : []

    return (
      <div className="space-y-2 mt-2">
        {/* UNDERSTAND阶段：显示原始问题 */}
        {meta.phase === 'understand' && meta.query && (
          <div className="text-[11px] font-mono text-slate-600 bg-white border border-slate-200 rounded px-2 py-1">
            问题: {meta.query}
          </div>
        )}

        {/* STRATEGY阶段：显示策略 */}
        {meta.phase === 'strategy' && meta.strategy && (
          <div className="text-[11px] text-slate-600 bg-white border border-slate-200 rounded px-2 py-1">
            策略: {meta.strategy}
          </div>
        )}

        {/* QUERY阶段：显示检索Query */}
        {meta.phase === 'query' && meta.query && (
          <div className="text-[11px] font-mono text-blue-600 bg-blue-50 border border-blue-200 rounded px-2 py-1">
            Query: {meta.query}
          </div>
        )}

        {/* REACT阶段：显示反思内容 */}
        {meta.phase === 'reasoning' && (
          <>
            {meta.reasoning && (
              <div className="text-[11px] text-purple-600 bg-purple-50 border border-purple-200 rounded px-2 py-1">
                反思: {meta.reasoning}
              </div>
            )}
            {/* 新增：显示LLM的reason */}
            {meta.reason && (
              <div className="text-[11px] text-purple-600 bg-purple-50 border border-purple-200 rounded px-2 py-1">
                LLM推理: {meta.reason}
              </div>
            )}
            {meta.confidence && (
              <div className="text-[11px] text-slate-500">
                置信度: <span className="font-medium text-slate-700">{Math.round(meta.confidence * 100)}%</span>
              </div>
            )}
          </>
        )}

        {/* SEARCH阶段：显示检索参数 */}
        {trace.data.type === 'search' && (
          <>
            {meta.query && (
              <div className="text-[11px] font-mono text-slate-600 bg-white border border-slate-200 rounded px-2 py-1">
                Query: {meta.query}
              </div>
            )}
            {meta.search_params && (
              <div className="space-y-1">
                <div className="text-[11px] text-slate-500">检索参数:</div>
                <div className="text-[11px] text-slate-600 bg-white border border-slate-200 rounded px-2 py-1">
                  top_k: {meta.search_params.top_k} | threshold: {meta.search_params.threshold} | domain: {meta.search_params.domain}
                </div>
              </div>
            )}
          </>
        )}

        {/* SEARCH_RESULT阶段：显示检索统计和样本 */}
        {trace.data.type === 'search_result' && (
          <>
            {typeof meta.hit_count === 'number' && (
              <div className="text-[11px] text-slate-500">
                命中数量: <span className="font-medium text-slate-700">{meta.hit_count}</span>
              </div>
            )}
            {Array.isArray(meta.tools) && meta.tools.length > 0 && (
              <div className="text-[11px] text-slate-500">
                工具: <span className="font-medium text-slate-700">{meta.tools.join(', ')}</span>
              </div>
            )}
            {Array.isArray(meta.steps) && meta.steps.length > 0 && (
              <div className="space-y-1">
                <div className="text-[11px] text-slate-500">步骤:</div>
                <div className="space-y-1 max-h-40 overflow-y-auto">
                  {meta.steps.map((st: any, i: number) => (
                    <div key={i} className="text-[11px] text-slate-600 bg-white border border-slate-200 rounded px-2 py-1">
                      <div className="font-mono text-slate-700">{String(st.tool || 'tool')}</div>
                      {st.args && (
                        <pre className="mt-0.5 text-[10px] bg-slate-50 border border-slate-200 rounded p-1 overflow-x-auto">{JSON.stringify(st.args, null, 2)}</pre>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
            {meta.processing_time && (
              <div className="text-[11px] text-slate-500">
                耗时: <span className="font-medium text-slate-700">{Math.round(meta.processing_time * 1000) / 1000}s</span>
              </div>
            )}
            {meta.query && (
              <div className="text-[11px] font-mono text-emerald-600 bg-emerald-50 border border-emerald-200 rounded px-2 py-1">
                检索Query: {meta.query}
              </div>
            )}
            {topExamples.length > 0 && (
              <div className="space-y-1">
                <div className="text-[11px] text-slate-500">命中样本:</div>
                <div className="space-y-1 max-h-48 overflow-y-auto">
                  {topExamples.map((example, idx) => (
                    <div
                      key={`${example.id ?? idx}-${idx}`}
                      className={`border rounded px-2 py-1 text-[11px] ${
                        example.is_placeholder
                          ? 'bg-blue-50 border-blue-200 text-blue-600 cursor-pointer hover:bg-blue-100'
                          : 'border-slate-200 bg-white text-slate-600'
                      }`}
                    >
                      <div className="flex justify-between gap-2">
                        <span className="font-medium text-slate-700 truncate">
                          {example.id || `#${idx + 1}`}
                        </span>
                        {typeof example.score === 'number' && (
                          <span className="text-slate-400">
                            {example.score.toFixed(3)}
                          </span>
                        )}
                      </div>
                      {example.content && (
                        <div className="mt-0.5 text-slate-500 leading-snug">
                          {example.content}
                        </div>
                      )}
                      {example.time_range && (
                        <div className="mt-0.5 text-slate-400 leading-snug">
                          {example.time_range}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </>
        )}

        {/* PLAN阶段：显示规划信息 */}
        {trace.data.type === 'planning' && (
          <>
            {meta.source_count && (
              <div className="text-[11px] text-slate-500">
                参考源数量: <span className="font-medium text-slate-700">{meta.source_count}</span>
              </div>
            )}
            {meta.strategy && (
              <div className="text-[11px] text-slate-600 bg-amber-50 border border-amber-200 rounded px-2 py-1">
                规划策略: {meta.strategy}
              </div>
            )}
          </>
        )}

        {/* 内容阶段附带信息（模型/回退/时间范围） */}
        {trace.data.type === 'content' && (
          <div className="text-[11px] text-slate-500">
            {meta.model_used && (
              <span className="mr-2">模型: <span className="font-medium text-slate-700">{meta.model_used}</span></span>
            )}
            {meta.fallback && (
              <span className="mr-2 text-amber-600">(回退摘要)</span>
            )}
            {meta.time_range && (
              <span className="mr-2">范围: <span className="font-medium text-slate-700">{meta.time_range}</span></span>
            )}
          </div>
        )}

        {/* 错误信息 */}
        {meta.error && (
          <div className="text-[11px] text-red-600 bg-red-50 border border-red-100 rounded px-2 py-1">
            错误: {meta.error}
          </div>
        )}
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full bg-white rounded-xl overflow-hidden">
      {/* 头部 */}
      <div className='flex items-center justify-between p-4 border-b border-slate-100 bg-gradient-to-r from-blue-50 to-indigo-50'>
        <div className='flex items-center gap-3'>
          <div className='w-10 h-10 bg-blue-600 rounded-full flex items-center justify-center'>
            <Bot className='h-6 w-6 text-white' />
          </div>
          <div>
            <div className='flex items-center gap-2'>
              <h3 className='font-semibold text-slate-900'>
                {useFastAgent ? 'Fast Memory Agent' : '记忆助手'}
              </h3>
              {useFastAgent && (
                <Zap className='h-4 w-4 text-yellow-500' />
              )}
            </div>
            <p className='text-xs text-slate-500'>
              {useFastAgent ? '基于最佳实践的高性能AI Agent' : '我可以帮您检索和总结视频内容'}
            </p>
          </div>
        </div>
        <div className='flex items-center gap-3'>
          {/* Fast Agent Toggle */}
          <button
            onClick={() => setUseFastAgent(!useFastAgent)}
            className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-medium transition-all ${
              useFastAgent
                ? 'bg-gradient-to-r from-yellow-500 to-orange-500 text-white shadow-md'
                : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
            }`}
          >
            <Zap className='h-3 w-3' />
            <span>{useFastAgent ? 'Fast模式' : '专家模式'}</span>
          </button>

          <button
            onClick={() => setShowSettings(!showSettings)}
            className='p-1.5 rounded-lg text-slate-600 hover:bg-slate-100 transition-colors'
          >
            <Settings2 className='h-4 w-4' />
          </button>

          <div className='flex items-center gap-2'>
            <div className='w-2 h-2 rounded-full bg-green-500 animate-pulse'></div>
            <span className='text-xs text-slate-600'>在线</span>
          </div>
        </div>
      </div>

      {/* 模式设置 */}
      <AnimatePresence>
        {showSettings && useFastAgent && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className='border-b border-slate-200 bg-gradient-to-r from-yellow-50 to-orange-50'
          >
            <div className='p-4 space-y-3'>
              <div className='flex items-center justify-between'>
                <span className='text-xs font-medium text-slate-700'>Fast Agent 状态</span>
              </div>

              <div className='grid grid-cols-3 gap-3 text-xs mb-3'>
                <div className='bg-white rounded-lg p-2'>
                  <div className='text-slate-500'>离线模式</div>
                  <div className='font-medium text-slate-900'>
                    {fastAgentStatus?.offline_mode ? '是' : '否'}
                  </div>
                </div>
                <div className='bg-white rounded-lg p-2'>
                  <div className='text-slate-500'>记忆服务</div>
                  <div className='font-medium text-slate-900'>
                    {fastAgentStatus?.memory_service_available ? '可用' : '不可用'}
                  </div>
                </div>
                <div className='bg-white rounded-lg p-2'>
                  <div className='text-slate-500'>FastAgent</div>
                  <div className='font-medium text-slate-900'>
                    {fastAgentStatus?.fast_agent_available ? '可用' : '不可用'}
                  </div>
                </div>
              </div>

              <div className='space-y-2'>
                <label className='text-xs font-medium text-slate-700'>记忆域</label>
                <input
                  type='text'
                  value={memoryDomain}
                  onChange={(e) => setMemoryDomain(e.target.value)}
                  placeholder='输入记忆域...'
                  className='w-full px-3 py-2 text-xs bg-white border border-slate-200 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent outline-none'
                />
                <p className='text-xs text-slate-500'>指定用于检索的记忆域，默认为 'demo_domain'</p>
              </div>
            </div>
          </motion.div>
        )}
        {showSettings && !useFastAgent && (
          <motion.div
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: 'auto', opacity: 1 }}
            exit={{ height: 0, opacity: 0 }}
            className='border-b border-slate-200 bg-gradient-to-r from-blue-50 to-indigo-50'
          >
            <div className='p-4 space-y-3'>
              <div className='text-xs text-slate-600'>专家模式（ReAct ≤ 3轮）</div>
              <label className='inline-flex items-center gap-2 text-xs text-slate-600'>
                <input type='checkbox' checked={showReasoning} onChange={(e) => setShowReasoning(e.target.checked)} />
                显示思维链
              </label>
              <div className='text-xs text-slate-500'>工具：时间线/对象/语音/人-事-时（自动选择）</div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* 消息列表 */}
      <div className='flex-1 overflow-y-auto p-4 space-y-4 bg-slate-50/50'>
        {chatLog.length === 0 ? (
          <div className='h-full flex items-center justify-center'>
            <div className='text-center max-w-sm'>
              <div className='w-16 h-16 bg-blue-100 rounded-2xl flex items-center justify-center mx-auto mb-4'>
                {useFastAgent ? (
                  <Zap className='h-8 w-8 text-yellow-600' />
                ) : (
                  <MessageSquare className='h-8 w-8 text-blue-600' />
                )}
              </div>
              <h4 className='font-medium text-slate-900 mb-2'>
                开始与{useFastAgent ? 'Fast Memory Agent' : '记忆助手'}对话
              </h4>
              <p className='text-sm text-slate-500 mb-4'>
                {useFastAgent
                  ? '基于最佳实践的高性能AI Agent - 性能提升2-3倍，流式实时反馈'
                  : '我可以帮您分析视频内容，回答关于知识图谱的问题'}
              </p>
              <div className='space-y-2'>
                <p className='text-xs font-medium text-slate-700'>建议问题：</p>
                <div className='flex flex-wrap gap-2 justify-center'>
                  {suggestedQuestions.slice(0, 2).map((q, i) => (
                    <button
                      key={i}
                      onClick={() => handleSuggestedQuestion(q)}
                      className='text-xs px-3 py-1.5 bg-white border border-slate-200 rounded-full hover:border-blue-300 hover:bg-blue-50 transition-colors text-slate-700'
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          </div>
        ) : (
          <div className='space-y-4'>
            <AnimatePresence>
              {chatLog.map((msg) => (
                <motion.div
                  key={msg.id}
                  initial={{ opacity: 0, y: 10, scale: 0.95 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, scale: 0.95 }}
                  transition={{ duration: 0.2 }}
                  className={`flex gap-3 ${
                    msg.type === 'user' ? 'justify-end' : 'justify-start'
                  }`}
                >
                  {msg.type === 'assistant' && (
                    <div className='flex-shrink-0 w-8 h-8 bg-blue-600 rounded-full flex items-center justify-center shadow-sm'>
                      <Bot className='h-4 w-4 text-white' />
                    </div>
                  )}

                  <div className={`max-w-[85%] ${msg.type === 'user' ? 'order-first' : ''}`}>
                    {/* 思维链在消息上方 */}
                    {msg.type === 'assistant' && msg.trace && (
                      <div className="mb-2">
                        <div className='flex items-center gap-1 px-1 justify-start'>
                          <button
                            onClick={() => {
                              const newExpanded = { ...expandedTraces }
                              if (expandedTraces[msg.id]) {
                                delete newExpanded[msg.id]
                              } else {
                                newExpanded[msg.id] = true
                              }
                              setExpandedTraces(newExpanded)
                            }}
                            className='flex items-center gap-1 px-2 py-0.5 text-xs text-slate-500 hover:text-blue-600 hover:bg-blue-50 rounded transition-colors'
                          >
                            {expandedTraces[msg.id] ? (
                              <>
                                <ChevronUp className='h-3 w-3' />
                                <span>折叠思维链</span>
                              </>
                            ) : (
                              <>
                                <ChevronDown className='h-3 w-3' />
                                <span>展开思维链</span>
                              </>
                            )}
                          </button>
                        </div>

                        {/* 思维链展开显示 */}
                        {expandedTraces[msg.id] && (
                          <motion.div
                            initial={{ height: 0, opacity: 0 }}
                            animate={{ height: 'auto', opacity: 1 }}
                            exit={{ height: 0, opacity: 0 }}
                            className='overflow-hidden'
                          >
                            <div className='bg-slate-50 rounded-lg p-3 border border-slate-200'>
                              <div className='flex items-center gap-2 mb-3'>
                                <Brain className='h-4 w-4 text-purple-600' />
                                <span className='text-xs font-medium text-slate-700'>Agent 思维链</span>
                              </div>
                              <div className='space-y-2'>
                                {msg.trace.reduce((acc, trace, _traceIdx) => {
                                  // 过滤重复的EXECUTING事件，只保留第一个
                                  if (trace.data.type === 'executing') {
                                    const hasExecuting = acc.find(t => t.data.type === 'executing')
                                    if (hasExecuting) {
                                      return acc
                                    }
                                  }
                                  acc.push(trace)
                                  return acc
                                }, [] as typeof msg.trace).map((trace, traceIdx) => {
                                  const visuals = getTraceVisuals(trace)
                                  const Icon = visuals.icon
                                  return (
                                    <div key={traceIdx} className='flex items-start gap-2'>
                                      <div className={`flex-shrink-0 w-5 h-5 rounded-full flex items-center justify-center ${visuals.badgeClass}`}>
                                        <Icon className={`h-3 w-3 ${visuals.iconClass}`} />
                                      </div>
                                      <div className='flex-1 min-w-0'>
                                        <div className='flex items-center gap-2 mb-1'>
                                          <span className='text-xs font-medium text-slate-700'>
                                            {visuals.label}
                                          </span>
                                          {visuals.badgeLabel && (
                                            <span className={`px-1.5 py-0.5 text-[10px] font-mono rounded ${visuals.badgeClass}`}>
                                              {visuals.badgeLabel}
                                            </span>
                                          )}
                                        </div>
                                        {renderTraceDetails(trace)}
                                      </div>
                                    </div>
                                  )
                                })}
                              </div>
                            </div>
                          </motion.div>
                        )}
                      </div>
                    )}

                    {/* 消息内容 */}
                    <div
                      className={`px-4 py-3 rounded-2xl shadow-sm ${
                        msg.type === 'user'
                          ? 'bg-gradient-to-br from-blue-600 to-blue-700 text-white rounded-tr-sm'
                          : 'bg-white border border-slate-200 text-slate-900 rounded-tl-sm'
                      }`}
                    >
                      <p className='text-sm whitespace-pre-wrap leading-relaxed'>{msg.content}</p>
                      {msg.isLoading && (
                        <div className='flex items-center gap-2 mt-2 text-slate-500'>
                          <Loader2 className='h-3 w-3 animate-spin' />
                          <span className='text-xs'>正在思考...</span>
                        </div>
                      )}
                    </div>

                    {/* 时间戳在消息下方 */}
                    <div className={`flex items-center gap-1 mt-1 px-1 ${
                      msg.type === 'user' ? 'justify-end' : 'justify-start'
                    }`}>
                      <span className='text-xs text-slate-400'>
                        {formatTime(msg.timestamp)}
                      </span>
                    </div>
                  </div>

                  {msg.type === 'user' && (
                    <div className='flex-shrink-0 w-8 h-8 bg-slate-700 rounded-full flex items-center justify-center shadow-sm'>
                      <User className='h-4 w-4 text-white' />
                    </div>
                  )}
                </motion.div>
              ))}
            </AnimatePresence>
            <div ref={messagesEndRef} />
          </div>
        )}
      </div>

      {/* 建议问题快捷区 */}
      {chatLog.length === 0 && (
        <div className='px-4 py-2 border-t border-slate-100 bg-white'>
          <div className='flex items-center gap-2 mb-2'>
            <Lightbulb className='h-4 w-4 text-amber-500' />
            <span className='text-xs font-medium text-slate-700'>快捷问题</span>
          </div>
          <div className='flex flex-wrap gap-2'>
            {suggestedQuestions.map((q, i) => (
              <button
                key={i}
                onClick={() => handleSuggestedQuestion(q)}
                className='text-xs px-3 py-2 bg-slate-100 hover:bg-blue-50 hover:border-blue-200 border border-slate-200 rounded-lg transition-colors text-slate-700'
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      )}

      {/* 输入区域 */}
      <div className='p-4 border-t border-slate-100 bg-white'>
        <form onSubmit={handleSubmit} className='flex gap-2'>
          <input
            ref={inputRef}
            type='text'
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder='输入您的问题...'
            className='flex-1 px-4 py-2.5 border border-slate-300 rounded-xl focus:ring-2 focus:ring-blue-500 focus:border-transparent outline-none transition-all text-sm'
            disabled={isLoading}
          />
          <button
            type='submit'
            disabled={!message.trim() || isLoading}
            className='px-5 py-2.5 bg-blue-600 hover:bg-blue-700 disabled:bg-slate-300 text-white rounded-xl font-medium transition-all flex items-center gap-2 shadow-sm hover:shadow-md disabled:cursor-not-allowed'
          >
            {isLoading ? (
              <Loader2 className='h-5 w-5 animate-spin' />
            ) : (
              <Send className='h-5 w-5' />
            )}
            <span className='hidden sm:inline'>发送</span>
          </button>
        </form>
        <p className='text-xs text-slate-400 mt-2 text-center'>
          按 Enter 发送，Shift + Enter 换行
        </p>
      </div>
    </div>
  )
}
