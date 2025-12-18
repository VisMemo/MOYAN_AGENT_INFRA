import { useEffect, useMemo, useRef, useState } from "react"
import { askQuestion, createJob, fetchGraphSnapshot, pollJob, selectVideo } from "../lib/api"
import { getDemoConfig } from "../lib/config"
import { GraphNode, GraphPayload, JobInfo, QuestionTurn, UploadResult } from "../lib/types"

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
  const pollTimer = useRef<number | null>(null)
  const cfg = useMemo(() => getDemoConfig(), [])

  useEffect(() => {
    return () => {
      if (pollTimer.current !== null) {
        window.clearTimeout(pollTimer.current)
      }
    }
  }, [])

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
      const g = await fetchGraphSnapshot(sourceId || upload?.filename || cfg.defaultRunId)
      setGraph(g)
    } catch (e) {
      setError(parseError(e))
    } finally {
      setIsFetchingGraph(false)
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
