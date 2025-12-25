export interface GraphNode {
  id: string
  label: string
  kind: GraphNodeKind
  time: number | null
  detail?: string
  metadata?: Record<string, unknown>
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
  start: number | null
  end: number | null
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
