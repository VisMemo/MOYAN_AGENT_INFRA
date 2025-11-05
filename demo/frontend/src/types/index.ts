export interface JobStatus {
  job_id: string
  status: 'pending' | 'processing' | 'completed' | 'failed'
  progress: number
  current_step?: string
  metrics?: Record<string, any>
  error?: string
}

export interface LogEntry {
  message: string
  timestamp: string
  type?: 'info' | 'success' | 'error' | 'warning'
}

export interface TimelineStep {
  name: string
  startedAt?: number
  finishedAt?: number
  duration?: number
  memoryDelta?: number
  stepType?: string
  details?: string[]
}

export interface GraphNode {
  id: number  // 后端返回的是 int
  label: string
  type: string
  size?: number
  color?: string
  x?: number
  y?: number
  attributes?: Record<string, any>
  degree?: number
  clip_id?: number
  timestamp?: number
}

export interface GraphEdge {
  // 后端使用 src/dst 字段名，同时支持 source/target 以保持兼容性
  id?: string
  src: number  // 后端字段
  dst: number  // 后端字段
  source?: number  // 兼容字段
  target?: number  // 兼容字段
  rel?: string  // 后端使用 rel 作为 label
  label?: string
  weight?: number
  color?: string
  type?: string
}

export interface GraphData {
  nodes: GraphNode[]
  edges: GraphEdge[]
  stats?: {
    nodeCount: number
    edgeCount: number
    memoryCount: number
  }
  faces?: string[]
}

export interface ChatMessage {
  id: string
  type: 'user' | 'assistant'
  content: string
  timestamp: Date
  trace?: ChatTrace[]
  isLoading?: boolean
}

export interface AgentEventPayload {
  type: string
  content: string
  timestamp?: number
  metadata?: Record<string, any>
}

export interface ChatTrace {
  stage: string
  data: AgentEventPayload
}

export interface PerformanceMetrics {
  totalTime: number
  stepTimes: Record<string, number>
  memoryUsage?: {
    created: number
    linked: number
  }
  throughput?: {
    fps: number
    processingSpeed: number
  }
}

export interface VideoUploadResponse {
  job_id: string
}

export interface SSEEvent {
  event: string
  data: any
}
