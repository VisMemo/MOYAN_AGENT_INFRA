import { buildMockGraph, buildMockQA, buildMockSearch } from "./mock-data"
import { getDemoConfig } from "./config"
import { resolveEvidenceMediaTime } from "./media-time"
import {
  EntityEquivalence,
  FaceSample,
  GraphPayload,
  JobInfo,
  JobProgress,
  ObjectSearchResult,
  QuestionTurn,
  SearchResult,
  SemanticSummary,
  SemanticTimelineItem,
  SpeechSearchResult,
  TimeSlice,
  TimeSliceEvent,
  UploadResult,
  VoiceSample
} from "./types"

export async function selectVideo({ path, runId }: { path: string; runId?: string }): Promise<UploadResult> {
  const cfg = getDemoConfig()
  const finalPath = path.trim() || cfg.defaultVideoPath
  if (!finalPath) {
    throw new Error("请输入服务器可访问的视频路径")
  }
  const name = runId || cfg.defaultRunId || finalPath.split("/").pop() || finalPath
  return { uploadId: finalPath, sizeBytes: 0, filename: name }
}

export async function createJob({ videoPath, runId }: { videoPath: string; runId?: string }): Promise<JobInfo> {
  const cfg = getDemoConfig()
  const path = videoPath.trim() || cfg.defaultVideoPath
  if (!path) {
    throw new Error("缺少视频路径")
  }
  const rid = runId?.trim() || cfg.defaultRunId || `task-${Date.now().toString(36)}`

  const resp = await fetch(`${cfg.apiBase}/ingest`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      path,
      tenant_id: cfg.tenantId,
      run_id: rid,
      user_ids: [cfg.userId],
      memory_domain: cfg.memoryDomain
    })
  })
  if (!resp.ok) {
    throw new Error(`job_create_failed:${resp.status}`)
  }
  const body = await resp.json()
  return { jobId: String(body.task_id || rid), status: body.status === "succeeded" ? "succeeded" : "running" }
}

export async function pollJob({ jobId }: { jobId: string }): Promise<{ job: JobInfo; progress: JobProgress | null }> {
  const cfg = getDemoConfig()
  if (!jobId) {
    throw new Error("缺少 jobId")
  }

  const resp = await fetch(`${cfg.apiBase}/ingest/${encodeURIComponent(jobId)}/status`)
  if (!resp.ok) {
    throw new Error(`job_poll_failed:${resp.status}`)
  }
  const body = await resp.json()
  const status = String(body.status || "running") as JobInfo["status"]
  const job: JobInfo = {
    jobId,
    status,
    error: body.error
  }

  // Extract progress data
  const rawProgress = body.progress
  let progress: JobProgress | null = null
  if (rawProgress && typeof rawProgress === "object") {
    progress = {
      steps: Array.isArray(rawProgress.steps) ? rawProgress.steps : [],
      steps_total: typeof rawProgress.steps_total === "number" ? rawProgress.steps_total : 9,
      run_latency_ms: typeof rawProgress.run_latency_ms === "number" ? rawProgress.run_latency_ms : null,
      trace_id: typeof rawProgress.trace_id === "string" ? rawProgress.trace_id : null,
      routing_ctx: rawProgress.routing_ctx,
      build_graph: rawProgress.build_graph,
      fusion: rawProgress.fusion,
      write_memory: rawProgress.write_memory
    }
  }

  return { job, progress }
}

export async function fetchGraphSnapshot(sourceId?: string): Promise<GraphPayload> {
  const cfg = getDemoConfig()
  if (cfg.useMock) {
    return buildMockGraph()
  }
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) {
    headers["x-api-key"] = cfg.apiKey
  }
  const src = sourceId?.trim() || cfg.defaultRunId
  const srcParam = src ? `&source_id=${encodeURIComponent(src)}` : ""

  const [segmentsRes, eventsRes, placesRes, timeslicesRes] = await Promise.all([
    fetchJson(`${cfg.apiBase}/graph/v0/segments?limit=400${srcParam}`, headers),
    fetchJson(`${cfg.apiBase}/graph/v0/events?limit=400${srcParam}`, headers),
    fetchJson(`${cfg.apiBase}/graph/v0/places?limit=200${srcParam}`, headers),
    fetchJson(`${cfg.apiBase}/graph/v0/timeslices?limit=400${srcParam}`, headers)
  ])

  return normalizeGraph({
    segments: segmentsRes.items || segmentsRes,
    events: eventsRes.items || eventsRes,
    places: placesRes.items || placesRes,
    timeslices: timeslicesRes.items || timeslicesRes,
    source_id: src || null
  })
}

export async function purgeGraphBySource({
  sourceId,
  deleteOrphans
}: {
  sourceId: string
  deleteOrphans?: boolean
}): Promise<{ result?: Record<string, number> }> {
  const cfg = getDemoConfig()
  const src = sourceId.trim()
  if (!src) {
    throw new Error("缺少 source_id")
  }
  const headers: Record<string, string> = { "Content-Type": "application/json", "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey
  const resp = await fetch(`${cfg.apiBase}/graph/v0/admin/purge_source`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      source_id: src,
      delete_orphans: Boolean(deleteOrphans)
    })
  })
  if (!resp.ok) {
    throw new Error(`purge_failed:${resp.status}`)
  }
  return resp.json()
}

export async function askQuestion({ question }: { question: string }): Promise<QuestionTurn> {
  const cfg = getDemoConfig()
  if (!question.trim()) {
    throw new Error("问题不能为空")
  }
  if (cfg.useMock || !cfg.enableQA) {
    const canned = buildMockQA()
    const hit = canned.find(item => question.includes("包裹") && item.id === "q2") || canned[0]
    return {
      ...hit,
      id: `qa-${Date.now().toString(36)}`,
      question
    }
  }
  const resp = await fetch(`${cfg.apiBase}/v1/agent/qa`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-api-key": cfg.apiKey
    },
    body: JSON.stringify({ question })
  })
  if (!resp.ok) {
    throw new Error(`qa_failed:${resp.status}`)
  }
  const body = await resp.json()
  return {
    id: String(body.id || `qa-${Date.now().toString(36)}`),
    question,
    answer: String(body.answer || ""),
    relatedNodeIds: Array.isArray(body.related_node_ids) ? body.related_node_ids : [],
    createdAt: Date.now()
  }
}

export async function searchMemory({
  query,
  runId,
  topk
}: {
  query: string
  runId?: string
  topk?: number
}): Promise<SearchResult> {
  const cfg = getDemoConfig()
  const q = query.trim()
  if (!q) {
    throw new Error("问题不能为空")
  }
  if (cfg.useMock) {
    return buildMockSearch()
  }
  const headers: Record<string, string> = { "Content-Type": "application/json", "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) {
    headers["x-api-key"] = cfg.apiKey
  }
  const rid = runId?.trim() || cfg.defaultRunId
  const body = {
    query: q,
    topk: typeof topk === "number" ? topk : 8,
    expand_graph: false,
    filters: {
      tenant_id: cfg.tenantId,
      run_id: rid,
      user_id: [cfg.userId],
      memory_domain: cfg.memoryDomain
    }
  }
  const resp = await fetch(`${cfg.apiBase}/search`, {
    method: "POST",
    headers,
    body: JSON.stringify(body)
  })
  if (!resp.ok) {
    throw new Error(`search_failed:${resp.status}`)
  }
  const payload = await resp.json()
  return {
    hits: Array.isArray(payload.hits) ? payload.hits : [],
    hints: typeof payload.hints === "string" ? payload.hints : "",
    trace: typeof payload.trace === "object" && payload.trace ? payload.trace : {}
  }
}

export async function speechSearch({
  keywords,
  runId,
  topk
}: {
  keywords: string[]
  runId?: string
  topk?: number
}): Promise<SpeechSearchResult> {
  const cfg = getDemoConfig()
  if (cfg.useMock) {
    return { utterances: [], trace: { mock: true } }
  }
  const cleaned = (keywords || []).map(k => k.trim()).filter(Boolean)
  if (!cleaned.length) {
    throw new Error("缺少关键词")
  }
  const headers: Record<string, string> = { "Content-Type": "application/json", "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey
  const rid = runId?.trim() || cfg.defaultRunId
  const body = {
    keywords: cleaned,
    topk: typeof topk === "number" ? topk : 12,
    filters: {
      tenant_id: cfg.tenantId,
      run_id: rid,
      user_id: [cfg.userId],
      memory_domain: cfg.memoryDomain
    }
  }
  const resp = await fetch(`${cfg.apiBase}/speech_search`, {
    method: "POST",
    headers,
    body: JSON.stringify(body)
  })
  if (!resp.ok) {
    throw new Error(`speech_search_failed:${resp.status}`)
  }
  const payload = await resp.json()
  const utterances = Array.isArray(payload.utterances) ? payload.utterances : []
  return {
    utterances: utterances.map((u: any) => ({
      entryId: String(u.entry_id || u.id || ""),
      text: String(u.text || ""),
      start: typeof u.start === "number" ? u.start : null,
      end: typeof u.end === "number" ? u.end : null,
      clip: typeof u.clip === "number" ? u.clip : null,
      score: typeof u.score === "number" ? u.score : undefined,
      source: typeof u.source === "string" ? u.source : undefined
    })),
    trace: typeof payload.trace === "object" && payload.trace ? payload.trace : {}
  }
}

export async function objectSearch({
  objects,
  query,
  runId,
  topk
}: {
  objects: string[]
  query?: string
  runId?: string
  topk?: number
}): Promise<ObjectSearchResult> {
  const cfg = getDemoConfig()
  if (cfg.useMock) {
    return { items: [], trace: { mock: true } }
  }
  const cleaned = (objects || []).map(o => o.trim()).filter(Boolean)
  if (!cleaned.length) {
    throw new Error("缺少对象关键词")
  }
  const headers: Record<string, string> = { "Content-Type": "application/json", "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey
  const rid = runId?.trim() || cfg.defaultRunId
  const body = {
    objects: cleaned,
    query: query || "",
    topk: typeof topk === "number" ? topk : 12,
    filters: {
      tenant_id: cfg.tenantId,
      run_id: rid,
      user_id: [cfg.userId],
      memory_domain: cfg.memoryDomain
    }
  }
  const resp = await fetch(`${cfg.apiBase}/object_search`, {
    method: "POST",
    headers,
    body: JSON.stringify(body)
  })
  if (!resp.ok) {
    throw new Error(`object_search_failed:${resp.status}`)
  }
  const payload = await resp.json()
  const items = Array.isArray(payload.items) ? payload.items : []
  return {
    items: items.map((it: any) => ({
      object: String(it.object || ""),
      query: String(it.query || ""),
      hits: Array.isArray(it.hits)
        ? it.hits.map((h: any) => ({
            id: String(h.id || ""),
            score: typeof h.score === "number" ? h.score : 0,
            content: String(h.content || ""),
            metadata: typeof h.metadata === "object" && h.metadata ? h.metadata : {}
          }))
        : []
    })),
    trace: typeof payload.trace === "object" && payload.trace ? payload.trace : {}
  }
}

export async function fetchEventEvidence({ eventId }: { eventId: string }): Promise<any> {
  const cfg = getDemoConfig()
  if (!eventId) {
    throw new Error("缺少 eventId")
  }
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) {
    headers["x-api-key"] = cfg.apiKey
  }
  const resp = await fetchJson(`${cfg.apiBase}/graph/v0/explain/event/${encodeURIComponent(eventId)}`, headers)
  return resp.item || resp
}

// TimeSlice Tree API functions

export async function fetchTimeSliceTree({
  rootKind = "media_day",
  sourceId,
  limit = 50
}: {
  rootKind?: string
  sourceId?: string
  limit?: number
}): Promise<TimeSlice[]> {
  const cfg = getDemoConfig()
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey

  const qs = new URLSearchParams()
  qs.set("root_kind", rootKind)
  if (sourceId) qs.set("source_id", sourceId)
  qs.set("limit", String(limit))

  const res = await fetchJson(`${cfg.apiBase}/graph/v0/timeslices/tree?${qs.toString()}`, headers)
  const items = Array.isArray(res.items) ? res.items : []
  return items.map((ts: any) => ({
    id: safeString(ts.id),
    label: safeString(ts.kind) || "timeslice",
    kind: safeString(ts.kind) || undefined,
    start: safeNumber(ts.t_media_start),
    end: safeNumber(ts.t_media_end),
    absStart: safeString(ts.t_abs_start) || null,
    absEnd: safeString(ts.t_abs_end) || null,
    granularityLevel: safeNumber(ts.granularity_level),
    parentId: safeString(ts.parent_id) || null,
    childCount: safeNumber(ts.child_count) ?? 0,
    eventCount: safeNumber(ts.event_count) ?? 0,
    timeOrigin: safeString(ts.time_origin) || undefined
  }))
}

export async function fetchTimeSliceChildren({
  timesliceId,
  limit = 100
}: {
  timesliceId: string
  limit?: number
}): Promise<TimeSlice[]> {
  const cfg = getDemoConfig()
  if (!timesliceId) throw new Error("缺少 timesliceId")
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey

  const qs = new URLSearchParams()
  qs.set("limit", String(limit))

  const res = await fetchJson(
    `${cfg.apiBase}/graph/v0/timeslices/${encodeURIComponent(timesliceId)}/children?${qs.toString()}`,
    headers
  )
  const items = Array.isArray(res.items) ? res.items : []
  return items.map((ts: any) => ({
    id: safeString(ts.id),
    label: safeString(ts.kind) || "timeslice",
    kind: safeString(ts.kind) || undefined,
    start: safeNumber(ts.t_media_start),
    end: safeNumber(ts.t_media_end),
    absStart: safeString(ts.t_abs_start) || null,
    absEnd: safeString(ts.t_abs_end) || null,
    granularityLevel: safeNumber(ts.granularity_level),
    parentId: safeString(ts.parent_id) || null,
    childCount: safeNumber(ts.child_count) ?? 0,
    eventCount: safeNumber(ts.event_count) ?? 0,
    timeOrigin: safeString(ts.time_origin) || undefined
  }))
}

export async function fetchTimeSliceEvents({
  timesliceId,
  limit = 100
}: {
  timesliceId: string
  limit?: number
}): Promise<TimeSliceEvent[]> {
  const cfg = getDemoConfig()
  if (!timesliceId) throw new Error("缺少 timesliceId")
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey

  const qs = new URLSearchParams()
  qs.set("limit", String(limit))

  const res = await fetchJson(
    `${cfg.apiBase}/graph/v0/timeslices/${encodeURIComponent(timesliceId)}/events?${qs.toString()}`,
    headers
  )
  const items = Array.isArray(res.items) ? res.items : []
  return items.map((ev: any) => ({
    id: safeString(ev.id),
    summary: safeString(ev.summary) || null,
    tAbsStart: safeString(ev.t_abs_start) || null,
    tAbsEnd: safeString(ev.t_abs_end) || null,
    eventType: safeString(ev.event_type) || null,
    action: safeString(ev.action) || null,
    actorId: safeString(ev.actor_id) || null,
    importance: safeNumber(ev.importance),
    entities: Array.isArray(ev.entities) ? ev.entities.map((ent: any) => ({
      id: safeString(ent.id),
      name: safeString(ent.name) || undefined,
      type: safeString(ent.type) || undefined
    })) : []
  }))
}

export async function fetchEntityFaceSamples({
  entityId,
  sourceId,
  limit
}: {
  entityId: string
  sourceId: string
  limit?: number
}): Promise<FaceSample[]> {
  const cfg = getDemoConfig()
  const eid = entityId.trim()
  const sid = sourceId.trim()
  if (!eid) throw new Error("缺少 entityId")
  if (!sid) throw new Error("缺少 sourceId")
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey

  const qs = new URLSearchParams()
  qs.set("subtype", "face")
  qs.set("source_id", sid)
  qs.set("limit", String(limit ?? 12))
  const url = `${cfg.apiBase}/graph/v0/entities/${encodeURIComponent(eid)}/evidences?${qs.toString()}`
  const res = await fetchJson(url, headers)
  const items = Array.isArray(res.items) ? res.items : Array.isArray(res) ? res : []
  return items.map((it: any) => ({
    evidenceId: String(it.id || ""),
    imageUrl: `${cfg.apiBase}/media/faces/${encodeURIComponent(String(it.id || ""))}.jpg`,
    label: String(it.subtype || "face"),
    time: resolveEvidenceMediaTime({
      offset: safeNumber(it.offset_in_segment),
      segmentStart: safeNumber(it.segment_t_media_start),
      segmentEnd: safeNumber(it.segment_t_media_end)
    })
  }) as FaceSample).filter((sample: FaceSample) => !!sample.evidenceId)
}

export async function fetchEntityVoiceSamples({
  entityId,
  sourceId,
  limit
}: {
  entityId: string
  sourceId: string
  limit?: number
}): Promise<VoiceSample[]> {
  const cfg = getDemoConfig()
  const eid = entityId.trim()
  const sid = sourceId.trim()
  if (!eid) throw new Error("缺少 entityId")
  if (!sid) throw new Error("缺少 sourceId")
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey

  const qs = new URLSearchParams()
  qs.set("subtype", "voice")
  qs.set("source_id", sid)
  qs.set("limit", String(limit ?? 12))
  const url = `${cfg.apiBase}/graph/v0/entities/${encodeURIComponent(eid)}/evidences?${qs.toString()}`
  const res = await fetchJson(url, headers)
  const items = Array.isArray(res.items) ? res.items : Array.isArray(res) ? res : []
  return items.map((it: any) => {
    const extras = it.extras && typeof it.extras === "object" ? it.extras : {}
    const segmentStart = safeNumber(it.segment_t_media_start)
    const segmentEnd = safeNumber(it.segment_t_media_end)
    const startRaw = safeNumber(extras.start_time) ?? safeNumber(it.offset_in_segment)
    const endRaw = safeNumber(extras.end_time)
    const start = resolveEvidenceMediaTime({
      offset: startRaw,
      segmentStart,
      segmentEnd
    })
    const end = resolveEvidenceMediaTime({
      offset: endRaw,
      segmentStart,
      segmentEnd
    })
    const speaker = String(extras.voice_tag || extras.speaker_id || it.speaker_id || "")
    return {
      evidenceId: String(it.id || ""),
      audioUrl: `${cfg.apiBase}/media/voices/${encodeURIComponent(String(it.id || ""))}.wav`,
      text: String(it.text || ""),
      speaker,
      start,
      end
    } as VoiceSample
  }).filter((sample: VoiceSample) => !!sample.evidenceId)
}

// Fetch pending entity equivalences (face/voice → character mappings)
export async function fetchPendingEquivalences({
  status = "pending",
  limit = 100
}: {
  status?: "pending" | "approved" | "rejected"
  limit?: number
} = {}): Promise<EntityEquivalence[]> {
  const cfg = getDemoConfig()
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey
  const qs = new URLSearchParams({ status, limit: String(limit) })
  try {
    const res = await fetchJson(`${cfg.apiBase}/graph/v0/admin/equiv/pending?${qs.toString()}`, headers)
    const items = Array.isArray(res.items) ? res.items : Array.isArray(res) ? res : []
    return items.map((it: any) => ({
      id: safeString(it.id),
      sourceId: safeString(it.source_id || it.sourceId || it.entity_id),
      targetName: safeString(it.target_name || it.targetName || it.character_name || it.name),
      confidence: safeNumber(it.confidence) ?? 0.5,
      status: safeString(it.status) as EntityEquivalence["status"] || "pending",
      sourceType: safeString(it.source_type || it.sourceType).toLowerCase().includes("voice") ? "voice" : "face",
      reviewer: safeString(it.reviewer),
      updatedAt: safeString(it.updated_at || it.updatedAt)
    })).filter((eq: EntityEquivalence) => eq.id && eq.sourceId)
  } catch {
    return []
  }
}

// Fetch semantic summary from VLM output
export async function fetchSemanticSummary({
  sourceId
}: {
  sourceId: string
}): Promise<SemanticSummary> {
  const cfg = getDemoConfig()
  const headers: Record<string, string> = { "X-Tenant-ID": cfg.tenantId }
  if (cfg.apiKey) headers["x-api-key"] = cfg.apiKey
  const src = sourceId?.trim() || cfg.defaultRunId
  const qs = src ? `?source_id=${encodeURIComponent(src)}` : ""
  try {
    const res = await fetchJson(`${cfg.apiBase}/graph/v0/semantic_summary${qs}`, headers)
    return {
      episodic: Array.isArray(res.episodic) ? res.episodic.map(String) : [],
      semantic: Array.isArray(res.semantic) ? res.semantic.map(String) : [],
      equivalence: Array.isArray(res.equivalence) ? res.equivalence.map((eq: any) => ({
        id: safeString(eq.id),
        sourceId: safeString(eq.source_id || eq.sourceId),
        targetName: safeString(eq.target_name || eq.targetName),
        confidence: safeNumber(eq.confidence) ?? 0.5,
        status: safeString(eq.status) as EntityEquivalence["status"] || "approved",
        sourceType: safeString(eq.source_type).toLowerCase().includes("voice") ? "voice" : "face"
      })) : []
    }
  } catch {
    return { episodic: [], semantic: [], equivalence: [] }
  }
}

// Build semantic timeline from graph events (extract VLM output)
export function buildSemanticTimeline(graph: GraphPayload | null): SemanticTimelineItem[] {
  if (!graph) return []
  const events = graph.nodes.filter(n => n.kind === "event")
  return events
    .filter(ev => ev.detail || ev.label)
    .map(ev => {
      const meta = (ev.metadata || {}) as Record<string, any>
      return {
        id: ev.id,
        text: ev.detail || ev.label,
        eventType: ev.eventType || safeString(meta.event_type) || null,
        action: ev.action || safeString(meta.action) || null,
        actorTag: safeString(meta.actor_tag || meta.actor_id) || null,
        timestamp: ev.time,
        start: safeNumber(meta.t_media_start),
        end: safeNumber(meta.t_media_end),
        clipId: safeNumber(meta.clip_id) !== null ? Math.floor(safeNumber(meta.clip_id)!) : null,
        segmentId: safeString(meta.segment_id) || null,
        importance: safeNumber(meta.importance),
        images: Array.isArray(meta.images) ? meta.images.map(String) : undefined
      }
    })
    .sort((a, b) => (a.timestamp ?? 0) - (b.timestamp ?? 0))
}

function normalizeGraph(raw: any): GraphPayload {
  if (!raw) {
    return buildMockGraph()
  }
  const sourceId = safeString(raw.source_id || raw.sourceId || "")
  const nodesById = new Map<string, any>()
  const edgesById = new Map<string, any>()
  const pendingRelations: Array<{ edgeId: string; sourceId: string; targetId: string; label: string }> = []

  const segmentStartById = new Map<string, number>()
  const segmentIds = new Set<string>()
  const eventIds = new Set<string>()

  const placesById = new Map<string, any>()
  if (Array.isArray(raw.places)) {
    raw.places.forEach((pl: any) => {
      const id = safeString(pl.id)
      if (!id) return
      if (sourceId && Array.isArray(pl.source_ids) && !pl.source_ids.includes(sourceId)) return
      placesById.set(id, pl)
    })
  }

  if (Array.isArray(raw.segments)) {
    raw.segments.forEach((seg: any, idx: number) => {
      const id = safeString(seg.id) || `seg_${idx}`
      const tStart = safeNumber(seg.t_media_start)
      const tEnd = safeNumber(seg.t_media_end)
      segmentIds.add(id)
      if (typeof tStart === "number") segmentStartById.set(id, tStart)
      upsertNode({
        nodesById,
        node: {
          id,
          label: `segment ${idx}`,
          kind: "segment",
          time: typeof tStart === "number" ? tStart : null,
          detail: buildSegmentDetail({ seg }),
          metadata: seg
        }
      })
      if (typeof tStart === "number" && typeof tEnd === "number") {
        // store richer range on metadata for later positioning / tooltips
        const stored = nodesById.get(id)
        if (stored) stored.metadata = { ...stored.metadata, t_media_start: tStart, t_media_end: tEnd }
      }
    })

    const ordered = Array.from(nodesById.values())
      .filter((n: any) => n.kind === "segment" && typeof n.time === "number")
      .sort((a: any, b: any) => (a.time ?? 0) - (b.time ?? 0))
    for (let i = 0; i < ordered.length - 1; i++) {
      const a = ordered[i]
      const b = ordered[i + 1]
      upsertEdge({
        edgesById,
        edge: { id: `edge_next_segment_${a.id}_${b.id}`, source: a.id, target: b.id, label: "NEXT_SEGMENT" }
      })
    }
  }

  if (Array.isArray(raw.events)) {
    raw.events.forEach((ev: any, idx: number) => {
      const id = safeString(ev.id) || `event_${idx}`
      eventIds.add(id)
      const segId = safeString(ev.segment_id)
      const evTime = inferEventTime({ ev, segId, segmentStartById })
      // Extract VLM structured output fields (P0-2)
      // Try top-level first, then fall back to metadata (Neo4j may store them differently)
      const evMeta = (ev.metadata && typeof ev.metadata === "object") ? ev.metadata : {}
      const eventType = safeString(ev.event_type) || safeString(evMeta.event_type) || null
      const action = safeString(ev.action) || safeString(evMeta.action) || null
      const actorId = safeString(ev.actor_id || ev.actor_tag) || safeString(evMeta.actor_id || evMeta.actor_tag) || null
      upsertNode({
        nodesById,
        node: {
          id,
          label: shortText(safeString(ev.summary) || `event ${idx}`),
          kind: "event",
          time: evTime,
          detail: safeString(ev.summary) || "",
          metadata: ev,
          eventType,
          action,
          actorId
        }
      })
      if (segId && segmentIds.has(segId)) {
        upsertEdge({
          edgesById,
          edge: { id: `edge_summarizes_${id}_${segId}`, source: id, target: segId, label: "SUMMARIZES" }
        })
      }

      const entityIds = Array.isArray(ev.entity_ids) ? ev.entity_ids : []
      entityIds.forEach((entIdRaw: any) => {
        const entId = safeString(entIdRaw)
        if (!entId) return
        upsertNode({
          nodesById,
          node: {
            id: entId,
            label: formatEntityLabel({ entityId: entId }),
            kind: "entity",
            time: evTime,
            detail: "",
            metadata: { id: entId }
          }
        })
        upsertEdge({
          edgesById,
          edge: { id: `edge_involves_${id}_${entId}`, source: id, target: entId, label: "INVOLVES" }
        })
      })

      const placeIds = Array.isArray(ev.place_ids) ? ev.place_ids : []
      placeIds.forEach((placeIdRaw: any) => {
        const placeId = safeString(placeIdRaw)
        if (!placeId) return
        const pl = placesById.get(placeId)
        upsertNode({
          nodesById,
          node: {
            id: placeId,
            label: safeString(pl?.name) || "place",
            kind: "place",
            time: evTime,
            detail: safeString(pl?.area_type) || "",
            metadata: pl || { id: placeId }
          }
        })
        upsertEdge({
          edgesById,
          edge: { id: `edge_occurs_at_${id}_${placeId}`, source: id, target: placeId, label: "OCCURS_AT" }
        })
      })

      const relations = Array.isArray(ev.relations) ? ev.relations : []
      relations.forEach((rel: any, ridx: number) => {
        const relType = safeString(rel?.type)
        const targetId = safeString(rel?.target_event_id)
        if (!relType || !targetId) return
        pendingRelations.push({
          edgeId: `edge_${relType}_${id}_${targetId}_${ridx}`,
          sourceId: id,
          targetId,
          label: relType
        })
      })
    })
  }

  // Process relation edges after all nodes are known to avoid dropping links to later events.
  pendingRelations.forEach(({ edgeId, sourceId, targetId, label }) => {
    if (!nodesById.has(sourceId) || !nodesById.has(targetId)) return
    upsertEdge({
      edgesById,
      edge: {
        id: edgeId,
        source: sourceId,
        target: targetId,
        label
      }
    })
  })

  const timeslices: any[] = []
  if (Array.isArray(raw.timeslices)) {
    raw.timeslices.forEach((ts: any, idx: number) => {
      const tsId = safeString(ts.id) || `ts_${idx}`
      // TimeSlice IDs contain source_id as prefix (e.g., "video1#ts_day_0")
      // Filter by source_id if provided, checking the ID prefix
      if (sourceId && !tsId.startsWith(sourceId + "#") && !tsId.includes(sourceId)) {
        return
      }
      timeslices.push({
        id: tsId,
        label: safeString(ts.kind) || "timeslice",
        kind: safeString(ts.kind) || undefined,
        start: safeNumber(ts.t_media_start) ?? null,
        end: safeNumber(ts.t_media_end) ?? null,
        parentId: safeString(ts.parent_id) || null,
        granularityLevel: safeNumber(ts.granularity_level) ?? null
      })
    })
  }

  return {
    nodes: Array.from(nodesById.values()),
    edges: Array.from(edgesById.values()),
    timeslices,
    summary: `Graph loaded (source_id=${sourceId || "N/A"})`
  }
}

async function fetchJson(url: string, headers: Record<string, string>): Promise<any> {
  const resp = await fetch(url, { headers })
  if (!resp.ok) {
    throw new Error(`http_error:${resp.status}`)
  }
  return resp.json()
}

function upsertNode({ nodesById, node }: { nodesById: Map<string, any>; node: any }) {
  const existing = nodesById.get(node.id)
  if (!existing) {
    nodesById.set(node.id, node)
    return
  }
  nodesById.set(node.id, { ...existing, ...node, metadata: { ...(existing.metadata || {}), ...(node.metadata || {}) } })
}

function upsertEdge({ edgesById, edge }: { edgesById: Map<string, any>; edge: any }) {
  if (!edge?.id) return
  if (edgesById.has(edge.id)) return
  edgesById.set(edge.id, edge)
}

function safeString(val: unknown): string {
  if (typeof val === "string") return val
  if (typeof val === "number") return String(val)
  return ""
}

function safeNumber(val: unknown): number | null {
  if (typeof val === "number" && !Number.isNaN(val)) return val
  if (typeof val === "string") {
    const n = Number(val)
    if (!Number.isNaN(n)) return n
  }
  return null
}

function shortText(text: string) {
  const t = (text || "").trim()
  if (!t) return ""
  if (t.length <= 36) return t
  return t.slice(0, 33) + "..."
}

function buildSegmentDetail({ seg }: { seg: any }) {
  const start = safeNumber(seg.t_media_start)
  const end = safeNumber(seg.t_media_end)
  const modality = safeString(seg.modality)
  const range = typeof start === "number" && typeof end === "number" ? `${start.toFixed(1)}s-${end.toFixed(1)}s` : "n/a"
  return [range, modality].filter(Boolean).join(" · ")
}

function inferEventTime({ ev, segId, segmentStartById }: { ev: any; segId: string; segmentStartById: Map<string, number> }) {
  if (segId && segmentStartById.has(segId)) return segmentStartById.get(segId) ?? null
  const mediaStart = safeNumber(ev.t_media_start)
  if (mediaStart !== null) return mediaStart
  // Avoid mixing absolute epoch seconds with media-relative timeline; fall back to unset.
  return null
}

function formatEntityLabel({ entityId }: { entityId: string }) {
  if (!entityId) return "entity"
  if (/^\d+$/.test(entityId)) return `entity ${entityId}`
  if (entityId.startsWith("person::")) {
    const parts = entityId.split("::")
    return `person ${parts[parts.length - 1].slice(0, 6)}`
  }
  if (entityId.startsWith("object::")) return entityId.replace("object::", "obj ")
  return entityId.slice(0, 14)
}
