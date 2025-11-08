import axios, { AxiosInstance } from 'axios'
import type {
  JobStatus,
  VideoUploadResponse,
  GraphData,
  ChatTrace,
  SSEEvent,
} from '@/types'

class ApiService {
  private client: AxiosInstance

  constructor() {
    this.client = axios.create({
      baseURL: '/api',
      timeout: 30000,
    })
  }

  // Performance monitoring APIs
  async getPerformanceMetrics(): Promise<any> {
    const response = await this.client.get('/performance/metrics')
    return response.data
  }

  async getPerformanceTimeline(): Promise<any> {
    const response = await this.client.get('/performance/timeline')
    return response.data
  }

  async testMemoryRetrieval(): Promise<any> {
    const response = await this.client.get('/memory/retrieval_test')
    return response.data
  }

  async runMemoryBenchmark(): Promise<any> {
    const response = await this.client.post('/memory/benchmark')
    return response.data
  }

  async createVideoJob(videoUrl: string): Promise<VideoUploadResponse> {
    const response = await this.client.post<VideoUploadResponse>('/video_jobs', {
      video_url: videoUrl,
    })
    return response.data
  }

  async uploadVideo(file: File): Promise<VideoUploadResponse> {
    const formData = new FormData()
    formData.append('file', file)
    const response = await this.client.post<VideoUploadResponse>('/video_jobs/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    })
    return response.data
  }

  async getJobStatus(jobId: string): Promise<JobStatus> {
    const response = await this.client.get<JobStatus>(`/video_jobs/${jobId}/status`)
    return response.data
  }

  async getGraphSnapshot(jobId: string): Promise<GraphData> {
    const response = await this.client.get<GraphData>(`/video_jobs/${jobId}/graph`)
    return response.data
  }

  async getCachedCtx(jobId: string): Promise<any> {
    const response = await this.client.get(`/video_jobs/${jobId}/cached_ctx`)
    return response.data
  }

  async listCachedJobs(): Promise<{ items: Array<{ video_name: string; job_id?: string; nodes: number; edges: number; mtime: number }> }> {
    const response = await this.client.get('/cached_jobs')
    return response.data
  }

  async getThumbnail(jobId: string): Promise<Blob> {
    const response = await this.client.get(`/video_jobs/${jobId}/thumbnail`, {
      responseType: 'blob',
    })
    return response.data
  }

  async getGraphImage(jobId: string): Promise<string> {
    const response = await this.client.get(`/video_jobs/${jobId}/graph_image`, {
      responseType: 'blob',
    })
    return URL.createObjectURL(response.data)
  }

  async sendChatMessage(
    jobId: string | null,
    message: string
  ): Promise<{ answer: string; trace: ChatTrace[] }> {
    const response = await this.client.post('/chat', {
      job_id: jobId,
      message,
    })
    return response.data
  }

  subscribeToSSE(
    jobId: string,
    onEvent: (event: SSEEvent) => void,
    onError?: (error: Event) => void
  ): EventSource {
    const eventSource = new EventSource(`/api/video_jobs/${jobId}/events`)

    eventSource.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        onEvent({ event: 'message', data })
      } catch (error) {
        console.error('Failed to parse SSE message:', error)
      }
    }

    eventSource.addEventListener('started', (event) => {
      const data = JSON.parse((event as MessageEvent).data)
      onEvent({ event: 'started', data })
    })

    eventSource.addEventListener('step_start', (event) => {
      const data = JSON.parse((event as MessageEvent).data)
      onEvent({ event: 'step_start', data })
    })

    eventSource.addEventListener('step_end', (event) => {
      const data = JSON.parse((event as MessageEvent).data)
      onEvent({ event: 'step_end', data })
    })

    eventSource.addEventListener('step_tick', (event) => {
      const data = JSON.parse((event as MessageEvent).data)
      onEvent({ event: 'step_tick', data })
    })

    eventSource.addEventListener('progress', (event) => {
      const data = JSON.parse((event as MessageEvent).data)
      onEvent({ event: 'progress', data })
    })

    eventSource.addEventListener('log', (event) => {
      const data = JSON.parse((event as MessageEvent).data)
      onEvent({ event: 'log', data })
    })

    eventSource.addEventListener('finished', () => {
      onEvent({ event: 'finished', data: {} })
    })

    eventSource.addEventListener('failed', (event) => {
      const data = JSON.parse((event as MessageEvent).data)
      onEvent({ event: 'failed', data })
    })

    if (onError) {
      eventSource.onerror = onError
    }

    return eventSource
  }

  async subscribeToChatStream(
    jobId: string | null,
    message: string,
    onChunk: (chunk: any) => void,
    onError?: (error: any) => void,
    options?: { mode?: 'fast' | 'react'; showReasoning?: boolean }
  ): Promise<void> {
    try {
      const response = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          job_id: jobId,
          message,
          mode: options?.mode,
          show_reasoning: options?.showReasoning,
        }),
      })

      if (!response.body) {
        throw new Error('No response body')
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()

      while (true) {
        const { done, value } = await reader.read()

        if (done) break

        const chunk = decoder.decode(value)
        const lines = chunk.split('\n')

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const data = JSON.parse(line.slice(6))
              onChunk(data)
            } catch (error) {
              console.error('Failed to parse SSE chunk:', error)
            }
          }
        }
      }
    } catch (error) {
      if (onError) {
        onError(error)
      }
      throw error
    }
  }

  // Fast Agent APIs
  async sendFastChatMessage(
    message: string,
    userId: string = 'demo_user',
    memoryDomain: string = 'demo_domain'
  ): Promise<any> {
    const response = await this.client.post('/fast-chat', {
      message,
      user_id: userId,
      memory_domain: memoryDomain,
    })
    return response.data
  }

  async subscribeToFastChatStream(
    message: string,
    userId: string = 'demo_user',
    memoryDomain: string = 'demo_domain',
    onChunk: (chunk: any) => void,
    onError?: (error: any) => void
  ): Promise<void> {
    try {
      const response = await fetch('/api/fast-chat/stream', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          message,
          user_id: userId,
          memory_domain: memoryDomain,
        }),
      })

      if (!response.body) {
        throw new Error('No response body')
      }

      const reader = response.body.getReader()
      const decoder = new TextDecoder()

      while (true) {
        const { done, value } = await reader.read()

        if (done) break

        const chunk = decoder.decode(value)
        const lines = chunk.split('\n')

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const data = JSON.parse(line.slice(6))
              onChunk(data)
            } catch (error) {
              console.error('Failed to parse SSE chunk:', error)
            }
          }
        }
      }
    } catch (error) {
      if (onError) {
        onError(error)
      }
      throw error
    }
  }

  async getFastAgentStatus(): Promise<any> {
    const response = await this.client.get('/fast-chat/status')
    return response.data
  }

  async getSemanticTimeline(jobId?: string): Promise<any> {
    try {
      const url = jobId ? `/semantic/timeline?job_id=${jobId}` : '/semantic/timeline'
      const response = await this.client.get(url)
      return response.data
    } catch (error) {
      // 将错误抛出，让上层 store 执行基于图谱的兜底构建，避免模拟数据干扰
      throw error
    }
  }

  async runPerformanceTest(payload: { job_id?: string; max_queries?: number; expand_graph?: boolean } = {}): Promise<any> {
    // 默认开启图扩展
    const payloadWithDefaults = {
      expand_graph: true,
      ...payload
    }
    const response = await this.client.post('/performance/test', payloadWithDefaults)
    return response.data
  }

  connectWebSocket(
    message: string,
    userId: string = 'demo_user',
    memoryDomain: string = 'demo_domain',
    onMessage: (data: any) => void,
    onError?: (error: any) => void
  ): WebSocket {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
    const wsUrl = `${protocol}//${window.location.host}/ws/fast-chat`

    const ws = new WebSocket(wsUrl)

    ws.onopen = () => {
      ws.send(JSON.stringify({
        message,
        user_id: userId,
        memory_domain: memoryDomain,
      }))
    }

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data)
        onMessage(data)
      } catch (error) {
        console.error('Failed to parse WebSocket message:', error)
      }
    }

    ws.onerror = (error) => {
      if (onError) {
        onError(error)
      }
    }

    return ws
  }
}

export const apiService = new ApiService()
