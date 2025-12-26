import { useEffect, useMemo, useRef, useState } from "react"
import {
  askQuestion,
  createJob,
  fetchEntityFaceSamples,
  fetchEntityVoiceSamples,
  fetchEventEvidence,
  fetchGraphSnapshot,
  fetchPendingEquivalences,
  fetchSemanticSummary,
  objectSearch,
  pollJob,
  purgeGraphBySource,
  searchMemory,
  selectVideo,
  speechSearch
} from "../lib/api"
import { getDemoConfig } from "../lib/config"
import { coerceNumber, resolveEvidenceMediaTime } from "../lib/media-time"
import {
  EntityEquivalence,
  FaceSample,
  GraphNode,
  GraphPayload,
  JobInfo,
  JobProgress,
  QuestionTurn,
  QuickAnswerState,
  SearchMode,
  SearchHit,
  SemanticSummary,
  UploadResult,
  VectorPoint,
  VoiceSample
} from "../lib/types"
import { buildPersonEntityId, getUtteranceSpeakerTag, normalizeSpeakerTag } from "../lib/speaker"

type EntityMediaState = {
  faces: FaceSample[]
  voices: VoiceSample[]
  isLoadingFaces: boolean
  isLoadingVoices: boolean
  faceError: string
  voiceError: string
}

export function useDemoController() {
  const [upload, setUpload] = useState<UploadResult | null>(null)
  const [job, setJob] = useState<JobInfo>({ jobId: "", status: "idle" })
  const [graph, setGraph] = useState<GraphPayload | null>(null)
  const [questions, setQuestions] = useState<QuestionTurn[]>([])
  const [selectedNodeId, setSelectedNodeId] = useState<string>("")
  const [error, setError] = useState<string>("")
  const [isUploading, setIsUploading] = useState(false)
  const [isPolling, setIsPolling] = useState(false)
  const [isFetchingGraph, setIsFetchingGraph] = useState(false)
  const [isExpanding, setIsExpanding] = useState(false)
  const [isSearching, setIsSearching] = useState(false)
  const [quickAnswer, setQuickAnswer] = useState<QuickAnswerState | null>(null)
  const [isQuickRunning, setIsQuickRunning] = useState(false)
  const [isPurging, setIsPurging] = useState(false)
  const [entityMedia, setEntityMedia] = useState<Record<string, EntityMediaState>>({})
  const [searchResults, setSearchResults] = useState<SearchHit[]>([])
  const [searchError, setSearchError] = useState<string>("")
  const [searchHints, setSearchHints] = useState<string>("")
  const [vectorPoints, setVectorPoints] = useState<VectorPoint[]>([])
  const [jobProgress, setJobProgress] = useState<JobProgress | null>(null)
  // Semantic data state
  const [equivalences, setEquivalences] = useState<EntityEquivalence[]>([])
  const [semanticSummary, setSemanticSummary] = useState<SemanticSummary>({ episodic: [], semantic: [], equivalence: [] })
  const [isLoadingSemantic, setIsLoadingSemantic] = useState(false)
  const pollTimer = useRef<number | null>(null)
  const expandedEventIds = useRef<Set<string>>(new Set())
  const faceSampleCache = useRef<Map<string, FaceSample[]>>(new Map())
  const voiceSampleCache = useRef<Map<string, VoiceSample[]>>(new Map())
  const cfg = useMemo(() => getDemoConfig(), [])
  const sourceId = useMemo(
    () => resolveSourceId({ upload, cfg }),
    [upload?.filename, upload?.uploadId, cfg.defaultRunId, cfg.defaultVideoPath]
  )

  useEffect(() => {
    return () => {
      if (pollTimer.current !== null) {
        window.clearTimeout(pollTimer.current)
      }
    }
  }, [])

  useEffect(() => {
    if (!graph) return
    if (!selectedNodeId) return
    if (isExpanding) return
    const node = graph.nodes.find(n => n.id === selectedNodeId)
    if (!node) return
    if (node.kind !== "event") return
    if (expandedEventIds.current.has(node.id)) return
    void expandEvent({ eventId: node.id })
  }, [graph, selectedNodeId])

  useEffect(() => {
    if (!graph) return
    if (!selectedNodeId) return
    const node = graph.nodes.find(n => n.id === selectedNodeId)
    if (!node) return
    if (node.kind !== "entity") return
    if (!sourceId) return
    void ensureEntityMedia({ entityId: node.id, sourceId, includeFaces: true, includeVoices: true })
  }, [graph, selectedNodeId, sourceId])

  useEffect(() => {
    if (!graph) return
    if (!selectedNodeId) return
    const node = graph.nodes.find(n => n.id === selectedNodeId)
    if (!node || node.kind !== "event") return
    if (!sourceId) return
    const speakerIds = collectEventSpeakerIds({ graph, eventId: node.id, tenantId: cfg.tenantId })
    const participantIds = collectEventParticipantIds({ graph, eventId: node.id })
    const faceIds = participantIds.filter(id => isLikelyPersonEntityId(id))

    faceIds.forEach(entityId => {
      void ensureEntityMedia({ entityId, sourceId, includeFaces: true, includeVoices: false })
    })
    speakerIds.forEach(entityId => {
      void ensureEntityMedia({ entityId, sourceId, includeFaces: true, includeVoices: true })
    })
  }, [graph, selectedNodeId, sourceId])

  useEffect(() => {
    faceSampleCache.current.clear()
    voiceSampleCache.current.clear()
    setEntityMedia({})
    setEquivalences([])
    setSemanticSummary({ episodic: [], semantic: [], equivalence: [] })
  }, [sourceId])

  useEffect(() => {
    setQuickAnswer(null)
  }, [sourceId])

  useEffect(() => {
    setVectorPoints(buildVectorPoints({ hits: searchResults, graph }))
  }, [searchResults, graph])

  async function handleUpload({ path, runId }: { path: string; runId?: string }) {
    setError("")
    if (isUploading) return
    setIsUploading(true)
    try {
      const res = await selectVideo({ path, runId: runId || cfg.defaultRunId })
      setUpload(res)
      setJob({ jobId: "", status: "idle" })
      setGraph(null)
    } catch (e) {
      setError(parseError(e))
    } finally {
      setIsUploading(false)
    }
  }

  async function startJob() {
    setError("")
    if (!upload?.uploadId) {
      setError("请先输入服务器可访问的视频路径。")
      return
    }
    try {
      const j = await createJob({ videoPath: upload.uploadId, runId: upload.filename })
      setJob(j)
      schedulePoll(j.jobId)
    } catch (e) {
      setError(parseError(e))
    }
  }

  async function schedulePoll(jobId: string) {
    if (!jobId) return
    if (pollTimer.current !== null) {
      window.clearTimeout(pollTimer.current)
    }
    setIsPolling(true)
    try {
      const { job: nextJob, progress } = await pollJob({ jobId })
      setJob(nextJob)
      if (progress) setJobProgress(progress)
      if (nextJob.status === "running") {
        pollTimer.current = window.setTimeout(() => schedulePoll(jobId), cfg.pollIntervalMs)
      } else {
        if (nextJob.status === "succeeded") {
          await refreshGraph()
        }
        setIsPolling(false)
      }
    } catch (e) {
      setIsPolling(false)
      setError(parseError(e))
    }
  }

  async function refreshGraph(requestedSourceId?: string) {
    setError("")
    setIsFetchingGraph(true)
    try {
      const g = await fetchGraphSnapshot(requestedSourceId || sourceId)
      setGraph(g)
      // Load semantic data after graph is loaded
      void loadSemanticData(requestedSourceId || sourceId)
    } catch (e) {
      setError(parseError(e))
    } finally {
      setIsFetchingGraph(false)
    }
  }

  async function loadSemanticData(src?: string) {
    setIsLoadingSemantic(true)
    try {
      const [eqPending, eqApproved, summary] = await Promise.all([
        fetchPendingEquivalences({ status: "pending", limit: 50 }),
        fetchPendingEquivalences({ status: "approved", limit: 50 }),
        fetchSemanticSummary({ sourceId: src || sourceId })
      ])
      // Merge pending and approved equivalences
      const allEquivs = [...eqApproved, ...eqPending]
      // Also include equivalences from semantic summary
      const summaryEquivs = summary.equivalence.filter(
        eq => !allEquivs.some(e => e.id === eq.id)
      )
      setEquivalences([...allEquivs, ...summaryEquivs])
      setSemanticSummary(summary)
    } catch {
      // Silent fail - semantic data is optional enhancement
    } finally {
      setIsLoadingSemantic(false)
    }
  }

  async function expandEvent({ eventId }: { eventId: string }) {
    if (!graph) return
    if (!eventId) return
    setIsExpanding(true)
    try {
      const data = await fetchEventEvidence({ eventId })
      const patch = buildEvidencePatch({ eventId, graph: graph, evidence: data })
      if (!patch) return
      expandedEventIds.current.add(eventId)
      setGraph(prev => mergeGraph({ base: prev, patch }))
    } catch (e) {
      setError(parseError(e))
    } finally {
      setIsExpanding(false)
    }
  }

  async function purgeGraph({ sourceId, deleteOrphans }: { sourceId: string; deleteOrphans?: boolean }) {
    const src = sourceId.trim()
    if (!src) {
      setError("缺少 source_id")
      return
    }
    if (isPurging) return
    setError("")
    setIsPurging(true)
    try {
      await purgeGraphBySource({ sourceId: src, deleteOrphans: deleteOrphans ?? true })
      expandedEventIds.current.clear()
      faceSampleCache.current.clear()
      voiceSampleCache.current.clear()
      setEntityMedia({})
      setGraph(null)
      setSelectedNodeId("")
      setSearchResults([])
      setSearchError("")
      setQuestions([])
      setQuickAnswer(null)
      // Clear semantic data
      setEquivalences([])
      setSemanticSummary({ episodic: [], semantic: [], equivalence: [] })
    } catch (e) {
      setError(parseError(e))
    } finally {
      setIsPurging(false)
    }
  }

  async function ensureEntityMedia({
    entityId,
    sourceId,
    includeFaces,
    includeVoices
  }: {
    entityId: string
    sourceId: string
    includeFaces: boolean
    includeVoices: boolean
  }) {
    if (!entityId || !sourceId) return
    const tasks: Promise<void>[] = []
    if (includeFaces) tasks.push(loadFaceSamples({ entityId, sourceId }))
    if (includeVoices) tasks.push(loadVoiceSamples({ entityId, sourceId }))
    await Promise.all(tasks)
  }

  function updateEntityMedia(entityId: string, patch: Partial<EntityMediaState>) {
    if (!entityId) return
    setEntityMedia(prev => {
      const current = prev[entityId] || {
        faces: [],
        voices: [],
        isLoadingFaces: false,
        isLoadingVoices: false,
        faceError: "",
        voiceError: ""
      }
      return {
        ...prev,
        [entityId]: { ...current, ...patch }
      }
    })
  }

  async function loadFaceSamples({ entityId, sourceId }: { entityId: string; sourceId: string }) {
    const key = `${entityId}::${sourceId}`
    const cached = faceSampleCache.current.get(key)
    if (cached) {
      updateEntityMedia(entityId, {
        faces: cached,
        isLoadingFaces: false,
        faceError: ""
      })
      return
    }
    updateEntityMedia(entityId, { isLoadingFaces: true, faceError: "" })
    try {
      const samples = await fetchEntityFaceSamples({ entityId, sourceId, limit: 18 })
      faceSampleCache.current.set(key, samples)
      updateEntityMedia(entityId, {
        faces: samples,
        isLoadingFaces: false,
        faceError: ""
      })
    } catch (e) {
      const msg = parseError(e)
      if (msg.includes("http_error:404")) {
        faceSampleCache.current.set(key, [])
        updateEntityMedia(entityId, {
          faces: [],
          isLoadingFaces: false,
          faceError: ""
        })
        return
      }
      updateEntityMedia(entityId, {
        faces: [],
        isLoadingFaces: false,
        faceError: msg
      })
      setError(msg)
    }
  }

  async function loadVoiceSamples({ entityId, sourceId }: { entityId: string; sourceId: string }) {
    const key = `${entityId}::${sourceId}`
    const cached = voiceSampleCache.current.get(key)
    if (cached) {
      updateEntityMedia(entityId, {
        voices: cached,
        isLoadingVoices: false,
        voiceError: ""
      })
      return
    }
    updateEntityMedia(entityId, { isLoadingVoices: true, voiceError: "" })
    try {
      const samples = await fetchEntityVoiceSamples({ entityId, sourceId, limit: 8 })
      voiceSampleCache.current.set(key, samples)
      updateEntityMedia(entityId, {
        voices: samples,
        isLoadingVoices: false,
        voiceError: ""
      })
    } catch (e) {
      const msg = parseError(e)
      if (msg.includes("http_error:404")) {
        voiceSampleCache.current.set(key, [])
        updateEntityMedia(entityId, {
          voices: [],
          isLoadingVoices: false,
          voiceError: ""
        })
        return
      }
      updateEntityMedia(entityId, {
        voices: [],
        isLoadingVoices: false,
        voiceError: msg
      })
      setError(msg)
    }
  }

  async function ask({ question }: { question: string }) {
    setError("")
    try {
      const res = await askQuestion({ question })
      setQuestions(prev => [res, ...prev].slice(0, 12))
    } catch (e) {
      setError(parseError(e))
    }
  }

  async function search({ query, mode, keywords, objects }: { query: string; mode: SearchMode; keywords?: string[]; objects?: string[] }) {
    const q = query.trim()
    if (!q && !keywords?.length && !objects?.length) return
    setSearchError("")
    setIsSearching(true)
    setSearchHints("")
    try {
      if (mode === "speech") {
        const kws = (keywords && keywords.length ? keywords : q.split(/\s+/)).filter(Boolean)
        const res = await speechSearch({ keywords: kws, runId: sourceId })
        const hits: SearchHit[] = (res.utterances || []).map((u, idx) => ({
          id: u.entryId || `utt_${idx}`,
          score: typeof u.score === "number" ? u.score : 0.5,
          entry: {
            id: u.entryId || `utt_${idx}`,
            modality: "audio",
            contents: [u.text],
            metadata: {
              start: u.start,
              end: u.end,
              clip: u.clip,
              source: u.source || "speech_search",
              kind: "utterance"
            }
          }
        }))
        setSearchResults(hits)
        return
      }
      if (mode === "object") {
        const objs = (objects && objects.length ? objects : q.split(/\s+/)).filter(Boolean)
        const res = await objectSearch({ objects: objs, query: q, runId: sourceId })
        const first = res.items[0]
        const hits: SearchHit[] = (first?.hits || []).map((h, idx) => ({
          id: h.id || `obj_${idx}`,
          score: typeof h.score === "number" ? h.score : 0,
          entry: {
            id: h.id || `obj_${idx}`,
            modality: "image",
            contents: [h.content || `object ${objs.join(",")}`],
            metadata: { ...(h.metadata || {}), kind: "evidence" }
          }
        }))
        setSearchResults(hits)
        return
      }
      const result = await searchMemory({ query: q, runId: sourceId })
      setSearchHints(result.hints || "")
      setSearchResults(result.hits)
    } catch (e) {
      setSearchError(parseError(e))
    } finally {
      setIsSearching(false)
    }
  }

  async function runQuickQuestion(kind: "speech_ai" | "object_red_cup" | "arrive_home" | "use_phone") {
    if (!graph) {
      setQuickAnswer({
        id: kind,
        title: "未加载图谱",
        summary: "请先运行 /ingest 并刷新图谱。",
        items: []
      })
      return
    }
    setIsQuickRunning(true)
    try {
      if (kind === "speech_ai") {
        const res = await speechSearch({ keywords: ["人工智能", "AI"], runId: sourceId })
        const items = res.utterances.slice(0, 10).map((u, idx) => ({
          id: u.entryId || `utt_${idx}`,
          title: u.text || "（空）",
          detail: formatTimeRange(u.start, u.end),
          time: u.start ?? null,
          targetId: resolveSegmentTarget({ graph, sourceId, clipId: u.clip, meta: {} })
        }))
        setQuickAnswer({
          id: kind,
          title: "我提到“人工智能”是在什么时候？",
          summary: items.length ? `命中 ${items.length} 条语音片段` : "未命中语音片段",
          items
        })
        return
      }

      if (kind === "object_red_cup") {
        const res = await objectSearch({ objects: ["cup"], query: "red", runId: sourceId })
        const first = res.items[0]
        const items = (first?.hits || []).slice(0, 10).map((hit, idx) => ({
          id: hit.id || `hit_${idx}`,
          title: hit.content || "匹配对象",
          detail: `score=${hit.score.toFixed(3)}`,
          targetId: resolveSegmentTarget({ graph, sourceId, meta: hit.metadata || {} })
        }))
        setQuickAnswer({
          id: kind,
          title: "画面里出现过红色的杯子吗？",
          summary: items.length ? `命中 ${items.length} 条结果` : "未命中对象结果",
          items
        })
        return
      }

      if (kind === "arrive_home") {
        const arrivalEvents = graph.nodes.filter(n => n.kind === "event" && isEventTagMatch(n, ["arrive_home"], ["arrival"]))
        const arrival = pickEarliestNode(arrivalEvents)
        if (!arrival) {
          setQuickAnswer({
            id: kind,
            title: "我回家后做的第一件事是什么？",
            summary: "未找到 arrive_home 事件（可检查 LLM/规则标签）。",
            items: []
          })
          return
        }
        const nextEdge = graph.edges.find(e => e.label === "NEXT_EVENT" && e.source === arrival.id)
        const nextEvent = nextEdge ? graph.nodes.find(n => n.id === nextEdge.target) : null
        const items = [
          {
            id: arrival.id,
            title: `回家事件：${arrival.label}`,
            detail: arrival.detail || "",
            time: arrival.time ?? null,
            targetId: arrival.id
          }
        ]
        if (nextEvent) {
          items.push({
            id: nextEvent.id,
            title: `下一件事：${nextEvent.label}`,
            detail: nextEvent.detail || "",
            time: nextEvent.time ?? null,
            targetId: nextEvent.id
          })
        }
        setQuickAnswer({
          id: kind,
          title: "我回家后做的第一件事是什么？",
          summary: nextEvent ? "找到下一事件" : "未找到 NEXT_EVENT 边",
          items
        })
        return
      }

      if (kind === "use_phone") {
        const phoneEvents = graph.nodes.filter(n => n.kind === "event" && isEventTagMatch(n, ["use_phone"], []))
        if (!phoneEvents.length) {
          setQuickAnswer({
            id: kind,
            title: "我昨天玩手机玩了多久？",
            summary: "未找到 use_phone 事件（可检查对象标签或规则）。",
            items: []
          })
          return
        }
        let total = 0
        const items = phoneEvents.map(n => {
          const dur = resolveEventDurationSec({ graph, node: n })
          if (typeof dur === "number") total += dur
          return {
            id: n.id,
            title: n.label,
            detail: typeof dur === "number" ? `${dur.toFixed(1)}s` : "无时长",
            time: n.time ?? null,
            targetId: n.id
          }
        })
        setQuickAnswer({
          id: kind,
          title: "我昨天玩手机玩了多久？",
          summary: `总计约 ${total.toFixed(1)}s（${phoneEvents.length} 个事件）`,
          items
        })
        return
      }
    } catch (e) {
      setQuickAnswer({
        id: kind,
        title: "查询失败",
        summary: parseError(e),
        items: []
      })
    } finally {
      setIsQuickRunning(false)
    }
  }

  function selectNode(id: string) {
    setSelectedNodeId(id)
  }

  function selectedNode(): GraphNode | null {
    if (!graph) return null
    return graph.nodes.find(n => n.id === selectedNodeId) || null
  }

  return {
    upload,
    job,
    graph,
    questions,
    entityMedia,
    sourceId,
    searchResults,
    searchError,
    searchHints,
    vectorPoints,
    jobProgress,
    quickAnswer,
    // Semantic data
    equivalences,
    semanticSummary,
    isLoadingSemantic,
    selectedNodeId,
    selectedNode,
    error,
    isUploading,
    isPolling,
    isFetchingGraph,
    isExpanding,
    isSearching,
    isQuickRunning,
    isPurging,
    handleUpload,
    startJob,
    refreshGraph,
    purgeGraph,
    ask,
    search,
    runQuickQuestion,
    selectNode,
    loadSemanticData
  }
}

function resolveSegmentTarget({
  graph,
  sourceId,
  clipId,
  meta
}: {
  graph: GraphPayload
  sourceId: string
  clipId?: number | null
  meta: Record<string, unknown>
}) {
  if (!graph) return undefined
  const segId = typeof meta["segment_id"] === "string" ? String(meta["segment_id"]) : typeof meta["segmentId"] === "string" ? String(meta["segmentId"]) : ""
  if (segId && graph.nodes.some(n => n.id === segId)) return segId
  if (typeof clipId === "number" && sourceId) {
    const candidate = `${sourceId}#${clipId}`
    if (graph.nodes.some(n => n.id === candidate)) return candidate
  }
  const clipMeta = meta["clip_id"] ?? meta["clip"]
  let clipNum: number | null = null
  if (typeof clipMeta === "number") {
    clipNum = clipMeta
  } else if (typeof clipMeta === "string") {
    const parsed = Number(clipMeta)
    if (!Number.isNaN(parsed)) clipNum = parsed
  }
  if (clipNum !== null && sourceId) {
    const candidate = `${sourceId}#${clipNum}`
    if (graph.nodes.some(n => n.id === candidate)) return candidate
  }
  return undefined
}

function isEventTagMatch(node: GraphNode, actions: string[], types: string[]) {
  const meta = node.metadata || {}
  const action = typeof meta["action"] === "string" ? String(meta["action"]) : ""
  const eventType = typeof meta["event_type"] === "string" ? String(meta["event_type"]) : ""
  return (actions.includes(action) && action) || (types.includes(eventType) && eventType)
}

function pickEarliestNode(nodes: GraphNode[]) {
  if (!nodes.length) return null
  const sorted = [...nodes].sort((a, b) => (a.time ?? 0) - (b.time ?? 0))
  return sorted[0]
}

function resolveEventDurationSec({ graph, node }: { graph: GraphPayload; node: GraphNode }) {
  const meta = node.metadata || {}
  const tStartRaw = typeof meta["t_abs_start"] === "string" ? Date.parse(String(meta["t_abs_start"])) : NaN
  const tEndRaw = typeof meta["t_abs_end"] === "string" ? Date.parse(String(meta["t_abs_end"])) : NaN
  if (!Number.isNaN(tStartRaw) && !Number.isNaN(tEndRaw) && tEndRaw >= tStartRaw) {
    return (tEndRaw - tStartRaw) / 1000.0
  }
  const segId = typeof meta["segment_id"] === "string" ? String(meta["segment_id"]) : ""
  if (segId) {
    const seg = graph.nodes.find(n => n.id === segId)
    const segMeta = seg?.metadata || {}
    if (typeof segMeta.t_media_start === "number" && typeof segMeta.t_media_end === "number") {
      return segMeta.t_media_end - segMeta.t_media_start
    }
  }
  return null
}

function formatTimeRange(start: number | null, end: number | null) {
  if (typeof start !== "number" && typeof end !== "number") return ""
  const s = typeof start === "number" ? `${start.toFixed(1)}s` : "?"
  const e = typeof end === "number" ? `${end.toFixed(1)}s` : "?"
  return `${s}–${e}`
}

function buildVectorPoints({ hits, graph }: { hits: SearchHit[]; graph: GraphPayload | null }): VectorPoint[] {
  if (!hits || !hits.length) return []
  const g = graph
  const timeVals: number[] = []
  const scoreVals: number[] = []
  const metaList = hits.map(h => (h.entry?.metadata as Record<string, any>) || {})
  metaList.forEach(m => {
    const t = typeof m.timestamp === "number" ? m.timestamp : typeof m.start === "number" ? m.start : null
    if (typeof t === "number" && !Number.isNaN(t)) timeVals.push(t)
  })
  hits.forEach(h => {
    if (typeof h.score === "number") scoreVals.push(h.score)
  })
  const tMin = timeVals.length ? Math.min(...timeVals) : 0
  const tMax = timeVals.length ? Math.max(...timeVals) : 1
  const sMin = scoreVals.length ? Math.min(...scoreVals) : 0
  const sMax = scoreVals.length ? Math.max(...scoreVals) : 1
  const spanT = Math.max(tMax - tMin, 1)
  const spanS = Math.max(sMax - sMin, 0.0001)

  function resolveTarget(meta: Record<string, any>, hitId: string): string | undefined {
    const candidates = [
      meta.event_id,
      meta.segment_id,
      meta.entity_id,
      meta.place_id,
      meta.utterance_id,
      meta.evidence_id,
      meta.clip_id ? `${meta.clip_id}` : "",
      hitId
    ]
      .map(v => (typeof v === "string" ? v : ""))
      .filter(Boolean)
    if (!g) return candidates[0]
    for (const cid of candidates) {
      if (g.nodes.some(n => n.id === cid)) return cid
    }
    return candidates[0]
  }

  return hits.map((hit, idx) => {
    const meta = (hit.entry?.metadata as Record<string, any>) || {}
    const t = typeof meta.timestamp === "number" ? meta.timestamp : typeof meta.start === "number" ? meta.start : null
    const score = typeof hit.score === "number" ? hit.score : undefined
    const normT = typeof t === "number" ? (t - tMin) / spanT : idx / Math.max(hits.length - 1, 1)
    const normS = score !== undefined ? (score - sMin) / spanS : 0.5
    const x = normT * 100
    const y = (1 - normS) * 100
    const kind = typeof meta.kind === "string" ? meta.kind : hit.entry?.kind || meta.modality || undefined
    const targetId = resolveTarget(meta, hit.id)
    return {
      id: hit.id,
      label: hit.entry?.contents?.[0] || hit.entry?.id || hit.id,
      targetId,
      kind: kind ? String(kind) : undefined,
      score,
      time: t ?? null,
      x,
      y,
      z: normS * 100
    }
  })
}

function resolveSourceId({ upload, cfg }: { upload: UploadResult | null; cfg: ReturnType<typeof getDemoConfig> }) {
  return (upload?.filename || cfg.defaultRunId || "").trim() || inferSourceId({ videoPath: upload?.uploadId || cfg.defaultVideoPath })
}

function parseError(err: unknown): string {
  if (!err) return "unknown_error"
  if (err instanceof Error) return err.message
  return String(err)
}

function inferSourceId({ videoPath }: { videoPath: string }) {
  const p = (videoPath || "").trim()
  if (!p) return ""
  const parts = p.split("/").filter(Boolean)
  return parts[parts.length - 1] || ""
}

function collectEventSpeakerIds({ graph, eventId, tenantId }: { graph: GraphPayload; eventId: string; tenantId?: string }) {
  const utteranceIds = new Set(
    graph.edges.filter(edge => edge.source === eventId).map(edge => edge.target)
  )
  const speakerIds = new Set(
    graph.edges
      .filter(edge => edge.label === "SPOKEN_BY" && utteranceIds.has(edge.source))
      .map(edge => edge.target)
  )
  if (tenantId) {
    graph.nodes
      .filter(node => node.kind === "utterance" && utteranceIds.has(node.id))
      .forEach(node => {
        const tag = normalizeSpeakerTag(getUtteranceSpeakerTag(node))
        if (!tag) return
        speakerIds.add(buildPersonEntityId(tenantId, tag))
      })
  }
  return Array.from(speakerIds)
}

function collectEventParticipantIds({ graph, eventId }: { graph: GraphPayload; eventId: string }) {
  const targetIds = new Set(
    graph.edges.filter(edge => edge.source === eventId).map(edge => edge.target)
  )
  return graph.nodes
    .filter(node => node.kind === "entity" && targetIds.has(node.id))
    .map(node => node.id)
}

function isLikelyPersonEntityId(entityId: string) {
  if (!entityId) return false
  return entityId.startsWith("face_") || entityId.startsWith("person::")
}

function mergeGraph({ base, patch }: { base: GraphPayload | null; patch: GraphPayload }) {
  if (!base) return patch
  const nodesById = new Map(base.nodes.map(n => [n.id, n]))
  patch.nodes.forEach(n => {
    const prev = nodesById.get(n.id)
    if (!prev) {
      nodesById.set(n.id, n)
      return
    }
    nodesById.set(n.id, { ...prev, ...n, metadata: { ...(prev.metadata || {}), ...(n.metadata || {}) } })
  })
  const edgesById = new Map(base.edges.map(e => [e.id, e]))
  patch.edges.forEach(e => {
    if (!edgesById.has(e.id)) edgesById.set(e.id, e)
  })
  const timeslicesById = new Map(base.timeslices.map(t => [t.id, t]))
  patch.timeslices.forEach(t => {
    if (!timeslicesById.has(t.id)) timeslicesById.set(t.id, t)
  })
  return {
    ...base,
    nodes: Array.from(nodesById.values()),
    edges: Array.from(edgesById.values()),
    timeslices: Array.from(timeslicesById.values()),
    summary: base.summary
  }
}

function buildEvidencePatch({ eventId, graph, evidence }: { eventId: string; graph: GraphPayload; evidence: any }): GraphPayload | null {
  if (!evidence) return null
  const eventNode = graph.nodes.find(n => n.id === eventId)
  if (!eventNode) return null
  const eventTime = typeof eventNode.time === "number" ? eventNode.time : null
  const eventSegment = resolveEventSegmentRange({ graph, eventId })

  const nodes: GraphPayload["nodes"] = []
  const edges: GraphPayload["edges"] = []

  const entities = Array.isArray(evidence.entities) ? evidence.entities : []
  entities.forEach((ent: any) => {
    const id = String(ent.id || "")
    if (!id) return
    nodes.push({
      id,
      kind: "entity",
      label: String(ent.manual_name || ent.cluster_label || id).slice(0, 18),
      time: eventTime,
      detail: String(ent.type || ""),
      metadata: ent
    })
  })

  const evidences = Array.isArray(evidence.evidences) ? evidence.evidences : []
  evidences.forEach((evd: any, idx: number) => {
    const id = String(evd.id || `evidence_${eventId}_${idx}`)
    const subtype = String(evd.subtype || "evidence")
    const offset = coerceNumber(evd.offset_in_segment)
    const time =
      resolveEvidenceMediaTime({
        offset,
        segmentStart: eventSegment.start,
        segmentEnd: eventSegment.end
      }) ?? eventTime
    nodes.push({
      id,
      kind: "evidence",
      label: subtype,
      time,
      detail: String(evd.text || ""),
      metadata: evd
    })
    edges.push({ id: `edge_supported_by_${eventId}_${id}`, source: eventId, target: id, label: "SUPPORTED_BY" })
  })

  const utterances = Array.isArray(evidence.utterances) ? evidence.utterances : []
  utterances.forEach((utt: any, idx: number) => {
    const id = String(utt.id || `utt_${eventId}_${idx}`)
    const time = coerceNumber(utt.t_media_start) ?? eventTime
    nodes.push({
      id,
      kind: "utterance",
      label: String(utt.raw_text || "").slice(0, 18) || "utterance",
      time,
      detail: String(utt.raw_text || ""),
      metadata: utt
    })
    edges.push({ id: `edge_utt_supported_by_${eventId}_${id}`, source: eventId, target: id, label: "SUPPORTED_BY" })
  })

  const nodeIds = new Set(nodes.map(n => n.id))
  const utteranceSpeakers = Array.isArray(evidence.utterance_speakers) ? evidence.utterance_speakers : []
  utteranceSpeakers.forEach((pair: any, idx: number) => {
    const utteranceId = String(pair.utterance_id || pair.utteranceId || "")
    const entityId = String(pair.entity_id || pair.entityId || "")
    if (!utteranceId || !entityId) return
    if (!nodeIds.has(utteranceId)) return
    if (!nodeIds.has(entityId)) {
      nodes.push({
        id: entityId,
        kind: "entity",
        label: entityId.slice(0, 18),
        time: eventTime,
        detail: "",
        metadata: { id: entityId }
      })
      nodeIds.add(entityId)
    }
    edges.push({
      id: `edge_spoken_by_${utteranceId}_${entityId}_${idx}`,
      source: utteranceId,
      target: entityId,
      label: "SPOKEN_BY"
    })
  })

  return { nodes, edges, timeslices: [], summary: "" }
}

function resolveEventSegmentRange({ graph, eventId }: { graph: GraphPayload; eventId: string }) {
  const edge = graph.edges.find(e => e.source === eventId && e.label === "SUMMARIZES")
  if (!edge) return { start: null, end: null }
  const seg = graph.nodes.find(n => n.id === edge.target && n.kind === "segment")
  if (!seg) return { start: null, end: null }
  const meta = seg.metadata && typeof seg.metadata === "object" ? (seg.metadata as any) : {}
  return {
    start: coerceNumber(meta.t_media_start ?? seg.time),
    end: coerceNumber(meta.t_media_end)
  }
}
