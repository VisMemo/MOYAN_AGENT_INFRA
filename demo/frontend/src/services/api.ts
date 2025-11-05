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
    onError?: (error: any) => void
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
      // 如果 API 不可用，返回模拟数据
      console.warn('语义时序 API 不可用，使用模拟数据')
      return {
        provider: 'VisMemo',
        origin: 'Video Analysis',
        adapter: 'CLIP-based',
        segments: 72,
        duration: '2000.59s',
        time_range: '0.00s → 2000.59s',
        total_clips: 72,
        events: [
          { id: '01', clip: 0, time_range: '[0.00–28.01s]', description: '画面开始时，三位女性坐在沙发上，其中两人身体放松，一人（face_0）手持手机。' },
          { id: '02', clip: 1, time_range: '[28.01–56.02s]', description: 'face_0 起身，走向电视柜附近，似乎在查看或操作。' },
          { id: '03', clip: 2, time_range: '[56.02–84.03s]', description: 'face_0 完成操作后，回到沙发上，与另外两人一同继续观看电视。' },
          { id: '04', clip: 3, time_range: '[84.03–112.03s]', description: '三位女性的姿态和表情显示她们都在专心观看电视，氛围轻松。' },
          { id: '05', clip: 4, time_range: '[112.03–140.04s]', description: '三人围坐在客厅的沙发上，一位女士手中的遥控器指向电视。' },
          { id: '06', clip: 5, time_range: '[140.04–168.05s]', description: '电视屏幕首先切换到TCL品牌Logo，随后出现奥运五环标志，表明可能与体育赛事相关。' },
          { id: '07', clip: 6, time_range: '[168.05–196.06s]', description: '接着，电视屏幕进入会员购买界面，显示不同的VIP套餐和价格，暗示可能需要付费观看内容。' },
          { id: '08', clip: 7, time_range: '[196.06–224.07s]', description: '随后，屏幕切换到节目分类界面，呈现出"电影"、"电视剧"等多种内容选项。' },
        ],
        statistics: {
          node_count: 156,
          edge_count: 243,
          segment_count: 72,
          avg_clip_duration: 27.8
        }
      }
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
