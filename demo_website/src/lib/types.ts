export interface GraphNode {
  id: string
  label: string
  kind: GraphNodeKind
  time: number | null
  detail?: string
  metadata?: Record<string, unknown>
  // VLM semantic output fields (P0-2)
  eventType?: string | null  // e.g., "meeting", "call", "walk", "eat"
  action?: string | null     // e.g., "lock", "unlock", "use_phone", "talk"
  actorId?: string | null    // Entity ID of the actor
}

export interface GraphEdge {
  id: string
  source: string
  target: string
  label: string
  weight?: number
}

export interface TimeSlice {
  id: string
  label: string
  kind?: string  // e.g., "media_day", "media_hour", "media_window", "dialog_session"
  start: number | null   // t_media_start
  end: number | null     // t_media_end
  absStart?: string | null  // t_abs_start (ISO)
  absEnd?: string | null    // t_abs_end (ISO)
  granularityLevel?: number | null  // in seconds (3600=hour, 86400=day)
  parentId?: string | null  // parent TimeSlice ID for hierarchy
  childCount?: number       // number of child TimeSlices (for drill-down)
  eventCount?: number       // number of Events covered
  timeOrigin?: string       // "media" or "abs"
}

export interface TimeSliceEvent {
  id: string
  summary?: string | null
  tAbsStart?: string | null
  tAbsEnd?: string | null
  eventType?: string | null
  action?: string | null
  actorId?: string | null
  importance?: number | null
  entities?: Array<{ id: string; name?: string; type?: string }>
}

export interface GraphPayload {
  nodes: GraphNode[]
  edges: GraphEdge[]
  timeslices: TimeSlice[]
  summary: string
}

export interface UploadResult {
  uploadId: string
  sizeBytes: number
  filename: string
}

export interface JobInfo {
  jobId: string
  status: "idle" | "running" | "succeeded" | "failed"
  error?: string
}

export interface QuestionTurn {
  id: string
  question: string
  answer: string
  relatedNodeIds: string[]
  createdAt: number
}

export type GraphNodeKind = "segment" | "entity" | "place" | "event" | "utterance" | "evidence"

export interface FaceSample {
  evidenceId: string
  imageUrl: string
  label: string
  time: number | null
}

export interface VoiceSample {
  evidenceId: string
  audioUrl: string
  text: string
  speaker: string
  start: number | null
  end: number | null
}

export interface SearchEntry {
  id: string
  kind?: string
  modality?: string
  contents?: string[]
  metadata?: Record<string, unknown>
}

export interface SearchHit {
  id: string
  score: number
  entry: SearchEntry
}

export interface SearchResult {
  hits: SearchHit[]
  hints?: string
  trace?: Record<string, unknown>
}

export type SearchMode = "semantic" | "speech" | "object"

export interface SpeechSearchUtterance {
  entryId: string
  text: string
  start: number | null
  end: number | null
  clip: number | null
  score?: number
  source?: string
}

export interface SpeechSearchResult {
  utterances: SpeechSearchUtterance[]
  trace?: Record<string, unknown>
}

export interface ObjectSearchHit {
  id: string
  score: number
  content?: string
  metadata?: Record<string, unknown>
}

export interface ObjectSearchResultItem {
  object: string
  query: string
  hits: ObjectSearchHit[]
}

export interface ObjectSearchResult {
  items: ObjectSearchResultItem[]
  trace?: Record<string, unknown>
}

export interface QuickAnswerItem {
  id: string
  title: string
  detail?: string
  time?: number | null
  targetId?: string
}

export interface QuickAnswerState {
  id: string
  title: string
  summary?: string
  items: QuickAnswerItem[]
  error?: string
}

export interface VectorPoint {
  id: string
  label: string
  targetId?: string
  kind?: string
  score?: number
  time?: number | null
  x: number
  y: number
  z?: number
}

// Pipeline latency tracking
export interface StepLatency {
  name: string
  status: string
  latency_ms: number | null
  attempt: number | null
  attempts: number | null
}

export interface JobProgress {
  steps: StepLatency[]
  steps_total: number
  run_latency_ms: number | null
  trace_id: string | null
  routing_ctx?: {
    tenant_id?: string
    run_id?: string
    user_id?: string[]
    memory_domain?: string
  }
  build_graph?: {
    vg_nodes?: number
    vg_edges?: number
    node_types?: Record<string, number>
    edge_types?: Record<string, number>
  }
  fusion?: {
    face_links?: number
    voice_links?: number
    semantic_links?: number
    episodes?: number
  }
  write_memory?: {
    written?: number
    mapped_entries?: number
    mapped_edges?: number
  }
}

// VLM Semantic Output Types
export interface SemanticTimelineItem {
  id: string
  text: string
  eventType?: string | null
  action?: string | null
  actorTag?: string | null
  timestamp?: number | null
  start?: number | null
  end?: number | null
  clipId?: number | null
  segmentId?: string | null
  importance?: number | null
  images?: string[]
}

export interface EntityEquivalence {
  id: string
  sourceId: string        // e.g., "face_1"
  targetName: string      // e.g., "John"
  confidence: number
  status: "pending" | "approved" | "rejected"
  sourceType: "face" | "voice"
  reviewer?: string
  updatedAt?: string
}

export interface SemanticSummary {
  episodic: string[]      // Time-bound facts
  semantic: string[]      // General knowledge
  equivalence: EntityEquivalence[]
}
