import { Button, Card, CardBody, CardHeader, Chip, Divider, Input, ScrollShadow } from "@nextui-org/react"
import { FormEvent, useMemo, useState } from "react"
import { GraphPayload, SearchHit } from "../lib/types"

export function SearchPanel({
  hits,
  isSearching,
  error,
  graph,
  onSearch,
  onSelectNode,
  selectedNodeId,
  className
}: {
  hits: SearchHit[]
  isSearching: boolean
  error: string
  graph: GraphPayload | null
  onSearch: ({ query }: { query: string }) => Promise<void>
  onSelectNode: (id: string) => void
  selectedNodeId: string
  className?: string
}) {
  const [text, setText] = useState("")
  const hitsWithTargets = useMemo(() => {
    return hits.map(hit => ({ hit, targetId: resolveTargetId(hit, graph) }))
  }, [hits, graph])

  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!text.trim()) return
    await onSearch({ query: text })
  }

  return (
    <Card className={`bg-zinc-900/50 backdrop-blur-md border border-white/10 flex flex-col shadow-lg ${className ?? ""}`.trim()}>
      <CardHeader className="flex items-center justify-between text-sm font-semibold text-zinc-200">
        <span>记忆检索（/search）</span>
        <Chip size="sm" variant="flat" color={isSearching ? "warning" : "success"}>
          {isSearching ? "检索中" : `${hits.length} 命中`}
        </Chip>
      </CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="flex flex-1 flex-col gap-3">
        <form onSubmit={handleSubmit} className="space-y-2">
          <Input
            placeholder="例如：谁在 30s 附近说话？"
            value={text}
            onChange={e => setText(e.target.value)}
            classNames={{
              inputWrapper: "bg-white/5 border border-white/10 text-zinc-200"
            }}
          />
          <Button color="secondary" type="submit" fullWidth isLoading={isSearching}>
            检索
          </Button>
        </form>
        {error ? <p className="text-xs text-red-300">{error}</p> : null}
        <ScrollShadow className="flex-1 space-y-3 pr-1">
          {hitsWithTargets.length === 0 ? (
            <p className="text-xs text-zinc-500">暂无结果。建议先跑完 /ingest 再检索。</p>
          ) : (
            hitsWithTargets.map(({ hit, targetId }) => (
              <div key={hit.id} className="rounded-lg border border-white/10 bg-white/5 p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <p className="text-[11px] uppercase tracking-[0.15em] text-zinc-500">命中</p>
                  <span className="text-[11px] text-zinc-400 font-mono">score {hit.score.toFixed(3)}</span>
                </div>
                <p className="text-sm text-zinc-200 leading-relaxed">{buildHitSummary(hit)}</p>
                <div className="flex items-center justify-between text-[11px] text-zinc-500">
                  <span>{formatMeta(hit)}</span>
                  {targetId ? (
                    <button
                      type="button"
                      onClick={() => onSelectNode(targetId)}
                      className={`text-[11px] px-2 py-1 rounded border border-white/10 ${targetId === selectedNodeId ? "text-emerald-300" : "text-zinc-300"}`}
                    >
                      定位节点
                    </button>
                  ) : null}
                </div>
              </div>
            ))
          )}
        </ScrollShadow>
      </CardBody>
    </Card>
  )
}

function buildHitSummary(hit: SearchHit) {
  const entry = hit.entry || {}
  const contents = Array.isArray(entry.contents) ? entry.contents : []
  if (contents.length) {
    return contents[0]
  }
  const fallback = entry.metadata && typeof entry.metadata === "object" ? (entry.metadata as any).text : ""
  return String(fallback || hit.id)
}

function formatMeta(hit: SearchHit) {
  const entry = hit.entry || {}
  const meta = entry.metadata && typeof entry.metadata === "object" ? (entry.metadata as any) : {}
  const modality = entry.modality || "unknown"
  const ts = typeof meta.timestamp === "number" ? `${meta.timestamp.toFixed(1)}s` : ""
  const runId = meta.run_id ? `run:${meta.run_id}` : ""
  return [modality, ts, runId].filter(Boolean).join(" · ") || ""
}

function resolveTargetId(hit: SearchHit, graph: GraphPayload | null) {
  if (!graph) return ""
  const entry = hit.entry || {}
  const meta = entry.metadata && typeof entry.metadata === "object" ? (entry.metadata as any) : {}
  const candidates = [
    meta.event_id,
    meta.segment_id,
    meta.entity_id,
    meta.place_id,
    meta.utterance_id,
    meta.evidence_id,
    entry.id,
    hit.id
  ]
    .map(v => (typeof v === "string" ? v : ""))
    .filter(Boolean)
  for (const cand of candidates) {
    if (graph.nodes.some(n => n.id === cand)) {
      return cand
    }
  }
  return ""
}
