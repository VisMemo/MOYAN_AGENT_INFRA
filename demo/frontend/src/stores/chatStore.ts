import { create } from 'zustand'
import type { ChatMessage } from '@/types'
import { apiService } from '@/services/api'
import { useCoreStore } from './coreStore'
import { useAppStore } from './appStore'

interface ChatState {
  chatLog: ChatMessage[]
  isTyping: boolean
  fastAgentStatus?: any
  performanceMetrics?: any

  actions: {
    sendChatMessage: (message: string, opts?: { mode?: 'fast'|'react'; showReasoning?: boolean }) => Promise<void>
    sendFastAgentMessage: (message: string, memoryDomain?: string) => Promise<void>
    clearChatHistory: () => void
    loadFastAgentStatus: () => Promise<void>
  }
}

export const useChatStore = create<ChatState>((set, get) => ({
  chatLog: [],
  isTyping: false,

  actions: {
    async sendChatMessage(message: string, opts?: { mode?: 'fast'|'react'; showReasoning?: boolean }) {
      // 优先使用 appStore 的 currentJob（视频处理流程统一管理在 appStore）
      const { currentJob } = useAppStore.getState()
      const { chatLog } = useChatStore.getState()

      const userMessage: ChatMessage = {
        id: Date.now().toString(),
        type: 'user',
        content: message,
        timestamp: new Date(),
      }

      const assistantMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        type: 'assistant',
        content: '',
        timestamp: new Date(),
        isLoading: true,
      }

      set({
        chatLog: [...chatLog, userMessage, assistantMessage],
        isTyping: true,
      })

      try {
        let executingContent = ''
        await apiService.subscribeToChatStream(
          currentJob,
          message,
          (chunk) => {
            console.log('[DEBUG] Received chunk:', chunk.type, chunk.content)
            set((state) => {
              const updatedChatLog = state.chatLog.map((msg) => {
                if (msg.id !== assistantMessage.id) return msg
                const updated = { ...msg }
                switch (chunk.type) {
                  case 'start':
                    updated.content = `🤖 ${chunk.content}`
                    updated.trace = [...(msg.trace || []), { stage: 'start', data: chunk }]
                    break
                  case 'thinking':
                    updated.content = `💭 ${chunk.content}`
                    updated.trace = [...(msg.trace || []), { stage: 'thinking', data: chunk }]
                    break
                  case 'search':
                    updated.content = `🔍 ${chunk.content}`
                    updated.trace = [...(msg.trace || []), { stage: 'search', data: chunk }]
                    break
                  case 'search_result':
                    updated.content = `📊 ${chunk.content}`
                    updated.trace = [...(msg.trace || []), { stage: 'search_result', data: chunk }]
                    break
                  case 'planning':
                    updated.content = `📝 ${chunk.content}`
                    updated.trace = [...(msg.trace || []), { stage: 'planning', data: chunk }]
                    break
                  case 'executing':
                    executingContent += chunk.content || ''
                    updated.content = executingContent
                    updated.trace = [...(msg.trace || []), { stage: 'executing', data: chunk }]
                    break
                  case 'content':
                    updated.content = (updated.content || '') + (chunk.content || '')
                    updated.isLoading = false
                    updated.trace = [...(msg.trace || []), { stage: 'content', data: chunk }]
                    break
                  case 'complete':
                    // 不要覆盖之前的回答内容，complete 仅标记结束
                    updated.isLoading = false
                    updated.trace = [...(msg.trace || []), { stage: 'complete', data: chunk }]
                    break
                  case 'error':
                    updated.content = `❌ ${chunk.content}`
                    updated.isLoading = false
                    updated.trace = [...(msg.trace || []), { stage: 'error', data: chunk }]
                    break
                }
                return updated
              })
              return { chatLog: updatedChatLog, isTyping: updatedChatLog.find((m) => m.id === assistantMessage.id)?.isLoading || false }
            })
          },
          (error) => {
            console.error('聊天错误:', error)
            set((state) => ({
              chatLog: state.chatLog.map((msg) =>
                msg.id === assistantMessage.id
                  ? { ...msg, content: '抱歉，发生错误', isLoading: false }
                  : msg
              ),
              isTyping: false,
            }))
          },
          { mode: opts?.mode, showReasoning: opts?.showReasoning }
        )
      } catch (error) {
        console.error('发送消息失败:', error)
        set((state) => ({
          chatLog: state.chatLog.map((msg) =>
            msg.id === assistantMessage.id
              ? { ...msg, content: '抱歉，发生错误', isLoading: false }
              : msg
          ),
          isTyping: false,
        }))
      }
    },

    clearChatHistory() {
      set({ chatLog: [] })
    },

    async sendFastAgentMessage(message: string, memoryDomain: string = 'demo_domain') {
      const { chatLog } = get()

      const userMessage: ChatMessage = {
        id: Date.now().toString(),
        type: 'user',
        content: message,
        timestamp: new Date(),
      }

      const assistantMessage: ChatMessage = {
        id: (Date.now() + 1).toString(),
        type: 'assistant',
        content: '',
        timestamp: new Date(),
        isLoading: true,
        trace: [],
      }

      // 用于累积执行过程中的内容
      let executingContent = ''

      set({
        chatLog: [...chatLog, userMessage, assistantMessage],
        isTyping: true,
      })

      try {
        await apiService.subscribeToFastChatStream(
          message,
          'demo_user',
          memoryDomain,
          (chunk) => {
            set((state) => {
              const updatedChatLog = state.chatLog.map((msg) => {
                if (msg.id === assistantMessage.id) {
                  const updatedMsg = { ...msg }

                  // 结构化事件处理 - 每个阶段有清晰的作用
                  if (chunk.type === 'start') {
                    // 开始事件 - 显示处理开始
                    updatedMsg.content = `🤖 ${chunk.content}`
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'start', data: chunk }]
                  } else if (chunk.type === 'thinking') {
                    // 思考事件 - 显示Agent的分析过程
                    updatedMsg.content = `💭 ${chunk.content}`
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'thinking', data: chunk }]
                  } else if (chunk.type === 'search') {
                    // 搜索事件 - 显示搜索过程
                    updatedMsg.content = `🔍 ${chunk.content}`
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'search', data: chunk }]
                  } else if (chunk.type === 'search_result') {
                    // 搜索结果事件 - 显示找到的内容数量
                    updatedMsg.content = `📊 ${chunk.content}`
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'search_result', data: chunk }]
                  } else if (chunk.type === 'planning') {
                    // 规划事件 - 显示开始生成回答
                    updatedMsg.content = `📝 ${chunk.content}`
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'planning', data: chunk }]
                  } else if (chunk.type === 'executing') {
                    // 执行事件 - 流式累积显示回答内容
                    executingContent += chunk.content
                    updatedMsg.content = executingContent
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'executing', data: chunk }]
                  } else if (chunk.type === 'complete') {
                    // 完成事件 - 重要！这是最终答案，不加前缀
                    updatedMsg.content = chunk.content  // 不加 "✅ " 前缀，直接显示答案
                    updatedMsg.isLoading = false
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'complete', data: chunk }]

                    // 更新性能指标
                    if (chunk.metadata?.processing_time) {
                      set({ performanceMetrics: chunk.metadata })
                    }
                  } else if (chunk.type === 'error') {
                    // 错误事件
                    updatedMsg.content = `❌ ${chunk.content}`
                    updatedMsg.isLoading = false
                    updatedMsg.trace = [...(msg.trace || []), { stage: 'error', data: chunk }]
                  }

                  return updatedMsg
                }
                return msg
              })

              return {
                chatLog: updatedChatLog,
                isTyping: updatedChatLog.find((m) => m.id === assistantMessage.id)?.isLoading || false,
              }
            })
          },
          (error) => {
            console.error('Fast Agent错误:', error)
            set((state) => ({
              chatLog: state.chatLog.map((msg) =>
                msg.id === assistantMessage.id
                  ? { ...msg, content: '抱歉，发生错误', isLoading: false }
                  : msg
              ),
              isTyping: false,
            }))
          }
        )
      } catch (error) {
        console.error('发送Fast Agent消息失败:', error)
        set((state) => ({
          chatLog: state.chatLog.map((msg) =>
            msg.id === assistantMessage.id
              ? { ...msg, content: '抱歉，发生错误', isLoading: false }
              : msg
          ),
          isTyping: false,
        }))
      }
    },

    async loadFastAgentStatus() {
      try {
        const status = await apiService.getFastAgentStatus()
        set({ fastAgentStatus: status })
      } catch (error) {
        console.error('获取Fast Agent状态失败:', error)
      }
    },
  },
}))
