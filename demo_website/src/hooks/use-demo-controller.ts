import { useEffect, useMemo, useRef, useState } from "react"
import { askQuestion, createJob, fetchEntityFaceSamples, fetchEventEvidence, fetchGraphSnapshot, pollJob, selectVideo } from "../lib/api"
import { getDemoConfig } from "../lib/config"
import { FaceSample, GraphNode, GraphPayload, JobInfo, QuestionTurn, UploadResult } from "../lib/types"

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
  const [isLoadingFaceSamples, setIsLoadingFaceSamples] = useState(false)
  const [faceSamples, setFaceSamples] = useState<FaceSample[]>([])
  const pollTimer = useRef<number | null>(null)
  const expandedEventIds = useRef<Set<string>>(new Set())
  const faceSampleCache = useRef<Map<string, FaceSample[]>>(new Map())
  const cfg = useMemo(() => getDemoConfig(), [])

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
    if (node.kind !== "entity") {
      setFaceSamples([])
      return
    }
    if (!isPersonEntity({ node })) {
      setFaceSamples([])
      return
    }
    const sourceId = inferSourceId({ videoPath: upload?.uploadId || cfg.defaultVideoPath }) || cfg.defaultRunId
    if (!sourceId) return
    void loadFaceSamples({ entityId: node.id, sourceId })
  }, [graph, selectedNodeId, upload?.filename])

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
      const { job: nextJob } = await pollJob({ jobId })
      setJob(nextJob)
      if (nextJob.status === "running") {
        pollTimer.current = window.setTimeout(() => schedulePoll(jobId), cfg.pollIntervalMs)
      } else {
        if (nextJob.status === "succeeded") {
          await refreshGraph(upload?.filename)
        }
        setIsPolling(false)
      }
    } catch (e) {
      setIsPolling(false)
      setError(parseError(e))
    }
  }

  async function refreshGraph(sourceId?: string) {
    setError("")
    setIsFetchingGraph(true)
    try {
      const inferred = inferSourceId({ videoPath: upload?.uploadId || cfg.defaultVideoPath }) || cfg.defaultRunId
      const g = await fetchGraphSnapshot(sourceId || inferred)
      setGraph(g)
    } catch (e) {
      setError(parseError(e))
    } finally {
      setIsFetchingGraph(false)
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

  async function loadFaceSamples({ entityId, sourceId }: { entityId: string; sourceId: string }) {
    const key = `${entityId}::${sourceId}`
    const cached = faceSampleCache.current.get(key)
    if (cached) {
      setFaceSamples(cached)
      return
    }
    setIsLoadingFaceSamples(true)
    try {
      const samples = await fetchEntityFaceSamples({ entityId, sourceId, limit: 18 })
      faceSampleCache.current.set(key, samples)
      setFaceSamples(samples)
    } catch (e) {
      setError(parseError(e))
      setFaceSamples([])
    } finally {
      setIsLoadingFaceSamples(false)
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
    selectedNodeId,
    selectedNode,
    error,
    isUploading,
    isPolling,
    isFetchingGraph,
    isExpanding,
    isLoadingFaceSamples,
    faceSamples,
    handleUpload,
    startJob,
    refreshGraph,
    ask,
    selectNode
  }
}

function parseError(err: unknown): string {
  if (!err) return "unknown_error"
  if (err instanceof Error) return err.message
  return String(err)
}

function isPersonEntity({ node }: { node: GraphNode }) {
  if (!node) return false
  if (node.id.startsWith("person::")) return true
  const meta = node.metadata || {}
  const typeVal = String((meta as any).type || "")
  if (typeVal.toUpperCase() === "PERSON") return true
  return false
}

function inferSourceId({ videoPath }: { videoPath: string }) {
  const p = (videoPath || "").trim()
  if (!p) return ""
  const parts = p.split("/").filter(Boolean)
  return parts[parts.length - 1] || ""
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
    const offset = typeof evd.offset_in_segment === "number" ? evd.offset_in_segment : null
    const time = typeof eventTime === "number" && typeof offset === "number" ? eventTime + offset : eventTime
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
    const time = typeof utt.t_media_start === "number" ? utt.t_media_start : eventTime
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

  return { nodes, edges, timeslices: [], summary: "" }
}
