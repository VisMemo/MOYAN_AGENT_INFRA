import { useState, useRef, useEffect } from 'react'
import { motion } from 'framer-motion'
import { Send, Bot, User, Loader2, Brain, Search, Eye, PenTool } from 'lucide-react'

interface ThinkingStep {
  id: string
  stage: 'understanding' | 'planning' | 'searching' | 'reflecting' | 'generating'
  content: string
  timestamp: Date
  metadata?: Record<string, any>
}

interface ChatMessage {
  id: string
  type: 'user' | 'assistant'
  content: string
  timestamp: Date
  isLoading?: boolean
  thinking?: ThinkingStep[]
}

const stageConfig = {
  understanding: {
    label: '理解问题',
    icon: Brain,
    color: 'from-blue-500 to-blue-600',
    textColor: 'text-blue-700'
  },
  planning: {
    label: '制定策略',
    icon: Search,
    color: 'from-purple-500 to-purple-600',
    textColor: 'text-purple-700'
  },
  searching: {
    label: '搜索记忆',
    icon: Search,
    color: 'from-green-500 to-green-600',
    textColor: 'text-green-700'
  },
  reflecting: {
    label: '分析结果',
    icon: Eye,
    color: 'from-orange-500 to-orange-600',
    textColor: 'text-orange-700'
  },
  generating: {
    label: '生成回答',
    icon: PenTool,
    color: 'from-pink-500 to-pink-600',
    textColor: 'text-pink-700'
  }
}

export function StreamThinkingChat() {
  const [message, setMessage] = useState('')
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [isLoading, setIsLoading] = useState(false)
  const [currentThinking, setCurrentThinking] = useState<ThinkingStep[]>([])
  const messagesEndRef = useRef<HTMLDivElement>(null)
  const thinkingRef = useRef<HTMLDivElement>(null)

  // 自动滚动到底部
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, currentThinking])

  // 思考过程自动滚动
  useEffect(() => {
    if (thinkingRef.current) {
      thinkingRef.current.scrollTop = thinkingRef.current.scrollHeight
    }
  }, [currentThinking])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!message.trim() || isLoading) return

    const userMessage = message.trim()
    setMessage('')
    setIsLoading(true)

    // 添加用户消息
    const userMsg: ChatMessage = {
      id: Date.now().toString(),
      type: 'user',
      content: userMessage,
      timestamp: new Date()
    }
    setMessages(prev => [...prev, userMsg])

    // 创建思考中的助手消息
    const assistantMsg: ChatMessage = {
      id: (Date.now() + 1).toString(),
      type: 'assistant',
      content: '',
      timestamp: new Date(),
      isLoading: true,
      thinking: []
    }
    setMessages(prev => [...prev, assistantMsg])
    setCurrentThinking([])

    try {
      await streamChat(userMessage, assistantMsg.id)
    } catch (error) {
      console.error('Chat error:', error)
    } finally {
      setIsLoading(false)
    }
  }

  const streamChat = async (content: string, messageId: string) => {
    const response = await fetch('/api/chat/stream', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({
        message: content,
      }),
    })

    if (!response.body) {
      throw new Error('No response body')
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    while (true) {
      const { done, value } = await reader.read()

      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')

      // 保留最后一行（可能不完整）
      buffer = lines.pop() || ''

      for (const line of lines) {
        if (line.startsWith('data: ')) {
          try {
            const data = JSON.parse(line.slice(6))
            handleStreamEvent(data, messageId)
          } catch (error) {
            console.error('Failed to parse SSE data:', error)
          }
        }
      }
    }
  }

  const handleStreamEvent = (data: any, messageId: string) => {
    switch (data.type) {
      case 'thinking':
        const thinkingStep: ThinkingStep = {
          id: Date.now().toString(),
          stage: data.stage,
          content: data.content,
          timestamp: new Date(),
          metadata: data.metadata
        }
        setCurrentThinking(prev => [...prev, thinkingStep])
        break

      case 'content':
        setMessages(prev => prev.map(msg =>
          msg.id === messageId
            ? {
                ...msg,
                content: msg.content + data.payload,
                thinking: currentThinking
              }
            : msg
        ))
        break

      case 'complete':
        setMessages(prev => prev.map(msg =>
          msg.id === messageId
            ? {
                ...msg,
                isLoading: false,
                thinking: currentThinking
              }
            : msg
        ))
        setCurrentThinking([])
        break

      case 'error':
        setMessages(prev => prev.map(msg =>
          msg.id === messageId
            ? {
                ...msg,
                content: '抱歉，处理时发生错误，请重试。',
                isLoading: false
              }
            : msg
        ))
        setCurrentThinking([])
        break
    }
  }

  return (
    <div className="flex flex-col h-full">
      {/* 消息列表 */}
      <div className="flex-1 overflow-y-auto p-4 space-y-4 min-h-0">
        {messages.length === 0 ? (
          <div className="h-full flex items-center justify-center text-slate-500">
            <div className="text-center">
              <Bot className="h-12 w-12 mx-auto mb-3 text-slate-300" />
              <p className="font-medium">开始与记忆 Agent 对话</p>
              <p className="text-sm mt-1">我会展示思考过程</p>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            {messages.map((msg) => (
              <div
                key={msg.id}
                className={`flex gap-3 ${msg.type === 'user' ? 'justify-end' : 'justify-start'}`}
              >
                {msg.type === 'assistant' && (
                  <div className="flex-shrink-0 w-8 h-8 bg-blue-100 rounded-full flex items-center justify-center">
                    <Bot className="h-5 w-5 text-blue-600" />
                  </div>
                )}

                <div className={`max-w-[80%] ${msg.type === 'user' ? 'order-2' : ''}`}>
                  {/* 思考过程 */}
                  {msg.thinking && msg.thinking.length > 0 && (
                    <div className="mb-3 bg-slate-50 border border-slate-200 rounded-lg p-3">
                      <div className="flex items-center gap-2 mb-2">
                        <Brain className="h-4 w-4 text-slate-600" />
                        <span className="text-xs font-semibold text-slate-600">思考过程</span>
                      </div>
                      <div ref={thinkingRef} className="max-h-48 overflow-y-auto space-y-2">
                        {msg.thinking.map((step, index) => {
                          const config = stageConfig[step.stage]
                          const Icon = config.icon

                          return (
                            <motion.div
                              key={step.id}
                              initial={{ opacity: 0, x: -10 }}
                              animate={{ opacity: 1, x: 0 }}
                              transition={{ delay: index * 0.1 }}
                              className="flex items-start gap-2 text-sm"
                            >
                              <div className={`p-1 rounded ${config.textColor} bg-gradient-to-r ${config.color} text-white`}>
                                <Icon className="h-3 w-3" />
                              </div>
                              <div className="flex-1">
                                <div className="font-medium text-slate-700">
                                  {config.label}
                                </div>
                                <div className="text-slate-600 text-xs">
                                  {step.content}
                                </div>
                              </div>
                              <div className="text-xs text-slate-400 shrink-0">
                                {step.timestamp.toLocaleTimeString()}
                              </div>
                            </motion.div>
                          )
                        })}
                      </div>
                    </div>
                  )}

                  {/* 消息内容 */}
                  <div
                    className={`px-4 py-2 rounded-lg ${
                      msg.type === 'user'
                        ? 'bg-blue-600 text-white'
                        : 'bg-white border border-slate-200 text-slate-900'
                    }`}
                  >
                    <p className="text-sm whitespace-pre-wrap">{msg.content}</p>
                    {msg.isLoading && (
                      <div className="flex items-center gap-1 mt-1">
                        <Loader2 className="h-3 w-3 animate-spin" />
                        <span className="text-xs">思考中...</span>
                      </div>
                    )}
                  </div>
                </div>

                {msg.type === 'user' && (
                  <div className="flex-shrink-0 w-8 h-8 bg-blue-600 rounded-full flex items-center justify-center order-3">
                    <User className="h-5 w-5 text-white" />
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* 输入框 */}
      <div className="border-t border-slate-200 p-4 bg-white">
        <form onSubmit={handleSubmit} className="flex gap-2">
          <input
            type="text"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder="询问关于视频内容的问题..."
            className="flex-1 px-4 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent outline-none text-sm"
            disabled={isLoading}
          />
          <button
            type="submit"
            disabled={!message.trim() || isLoading}
            className="px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-medium transition disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
          >
            {isLoading ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <Send className="h-4 w-4" />
            )}
            发送
          </button>
        </form>
      </div>
    </div>
  )
}
