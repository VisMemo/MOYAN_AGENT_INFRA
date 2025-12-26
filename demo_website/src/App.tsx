import { Card, CardBody, CardHeader, Chip, Divider } from "@nextui-org/react"
import { ChatPanel } from "./components/chat-panel"
import { EntityFaceSamples } from "./components/entity-face-samples"
import { EntityVoiceSamples } from "./components/entity-voice-samples"
import { GraphCanvas } from "./components/graph/graph-canvas"
import { TimelineLegend } from "./components/graph/timeline-legend"
import { JobStatus } from "./components/job-status"
import { LatencyPanel } from "./components/latency-panel"
import { QdrantVizPanel } from "./components/qdrant-viz"
import { QuickQuestionPanel } from "./components/quick-question-panel"
import { SearchPanel } from "./components/search-panel"
import { UploadPanel } from "./components/upload-panel"
import { useDemoController } from "./hooks/use-demo-controller"
import { getDemoConfig } from "./lib/config"
import { coerceNumber, resolveEvidenceMediaTime } from "./lib/media-time"
import { buildPersonEntityId, getUtteranceSpeakerTag, normalizeSpeakerTag } from "./lib/speaker"
import { FaceSample, GraphNode, GraphPayload, VoiceSample } from "./lib/types"

function App() {
  const {
    upload,
    job,
    graph,
    questions,
    entityMedia,
    searchResults,
    searchError,
    searchHints,
    vectorPoints,
    jobProgress,
    quickAnswer,
    selectedNode,
    selectedNodeId,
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
    selectNode
  } = useDemoController()

  const nodeDetail = selectedNode()
  const cfg = getDemoConfig()

  return (
    <div className="cursor-dark min-h-screen bg-background text-foreground font-sans antialiased selection:bg-blue-500/30">
      <div className="mx-auto max-w-7xl px-4 py-4 space-y-4">
        <HeaderBar graphSummary={graph?.summary || ""} />
        {error ? <div className="rounded-md border border-red-500/20 bg-red-500/10 px-4 py-3 text-sm text-red-200 shadow-sm">{error}</div> : null}
        <div className="grid gap-4 xl:grid-cols-[320px,1fr,360px]">
          <div className="space-y-3">
            <UploadPanel
              onUpload={handleUpload}
              onStartJob={startJob}
              onPurge={purgeGraph}
              upload={upload}
              isUploading={isUploading}
              isJobRunning={job.status === "running"}
              isPurging={isPurging}
            />
            <JobStatus
              job={job}
              isPolling={isPolling}
              onRefreshGraph={refreshGraph}
              isFetchingGraph={isFetchingGraph}
              isExpanding={isExpanding}
            />
            <LatencyPanel
              progress={jobProgress}
              isRunning={job.status === "running"}
            />
            <InfoPanel
              graph={graph}
              selected={nodeDetail}
              entityMedia={entityMedia}
              apiBase={cfg.apiBase}
              tenantId={cfg.tenantId}
            />
          </div>
          <Card className="h-[720px] bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg">
            <CardHeader className="flex items-center justify-between text-sm text-white/80">
              <div className="flex items-center gap-2">
                <span className="font-semibold">3D Temporal Graph</span>
                <Chip size="sm" variant="bordered" color="primary">
                  {graph ? `${graph.nodes.length} 节点 · ${graph.edges.length} 边` : "等待数据"}
                </Chip>
              </div>
              <TimelineLegend timeslices={graph?.timeslices || []} />
            </CardHeader>
            <Divider className="border-white/10" />
            <CardBody className="p-0 h-full">
              <GraphCanvas graph={graph} selectedId={selectedNodeId} onSelect={selectNode} />
            </CardBody>
          </Card>
          <div className="space-y-3">
            <QuickQuestionPanel
              answer={quickAnswer}
              isRunning={isQuickRunning}
              onRun={runQuickQuestion}
              onSelectNode={selectNode}
              className="h-[260px]"
            />
            <SearchPanel
              hits={searchResults}
              isSearching={isSearching}
              error={searchError}
              hints={searchHints}
              graph={graph}
              onSearch={search}
              onSelectNode={selectNode}
              selectedNodeId={selectedNodeId}
              className="h-[280px]"
            />
            <QdrantVizPanel points={vectorPoints} selectedNodeId={selectedNodeId} onSelect={selectNode} className="h-[260px]" />
            <ChatPanel questions={questions} onAsk={ask} selected={nodeDetail} className="h-[220px]" />
          </div>
        </div>
      </div>
    </div>
  )
}

function HeaderBar({ graphSummary }: { graphSummary: string }) {
  return (
    <Card className="bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg">
      <CardBody className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <p className="text-xs uppercase tracking-[0.2em] text-white/60">Memorization Agent Demo</p>
          <h1 className="text-2xl font-bold tracking-tight text-white">时序 3D 知识图谱</h1>
          <p className="text-sm text-zinc-400">
            上传视频生成多模态图谱，沿时间轴可视化节点/关系，并用 LLM 基于图谱检索回答。
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Chip variant="flat" size="sm" classNames={{ base: "bg-emerald-500/10", content: "text-emerald-400 font-medium" }}>Live 模式</Chip>
          <Chip variant="bordered" size="sm" classNames={{ base: "border-emerald-500/20", content: "text-emerald-400 font-medium" }}>Graph v0 API Ready</Chip>
        </div>
      </CardBody>
      {graphSummary ? (
        <>
          <Divider className="border-white/10" />
          <CardBody className="text-sm text-zinc-400 leading-relaxed">{graphSummary}</CardBody>
        </>
      ) : null}
    </Card>
  )
}

function InfoPanel({
  graph,
  selected,
  entityMedia,
  apiBase,
  tenantId
}: {
  graph: GraphPayload | null
  selected: GraphNode | null
  entityMedia: Record<string, EntityMediaSnapshot>
  apiBase: string
  tenantId: string
}) {
  const eventUtterances = selected && selected.kind === "event" ? extractRelatedNodes({ graph, eventId: selected.id, kind: "utterance" }) : []
  const eventEvidences = selected && selected.kind === "event" ? extractRelatedNodes({ graph, eventId: selected.id, kind: "evidence" }) : []
  const eventEntities = selected && selected.kind === "event" ? extractRelatedNodes({ graph, eventId: selected.id, kind: "entity" }) : []
  const eventPeople = eventEntities.filter(isLikelyPersonEntity)
  const eventSegment = selected && selected.kind === "event" ? resolveEventSegment({ graph, eventId: selected.id }) : null
  const eventClip = eventSegment ? buildSegmentClipUrl({ node: eventSegment, apiBase }) : null
  const eventAnchorTime = resolveSegmentAnchorTime({ segment: eventSegment, fallback: selected?.time ?? null })
  const utteranceSpeakers = buildUtteranceSpeakerMap(graph)
  const sortedUtterances = eventUtterances.slice().sort((a, b) => (a.time ?? 0) - (b.time ?? 0))
  const entitySnapshot = selected && selected.kind === "entity" ? getEntityMediaSnapshot(entityMedia, selected.id) : emptyEntityMedia()
  const segmentClip = selected && selected.kind === "segment" ? buildSegmentClipUrl({ node: selected, apiBase }) : null

  return (
    <Card className="bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg">
      <CardHeader className="text-sm font-semibold text-zinc-200">图谱摘要</CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="space-y-3 text-sm text-white/75">
        <div className="flex items-center justify-between">
          <span>节点</span>
          <Chip size="sm" variant="flat" color="primary">{graph ? graph.nodes.length : 0}</Chip>
        </div>
        <div className="flex items-center justify-between">
          <span>边</span>
          <Chip size="sm" variant="flat" color="secondary">{graph ? graph.edges.length : 0}</Chip>
        </div>
        <div className="flex items-center justify-between">
          <span>时间片</span>
          <Chip size="sm" variant="flat" color="warning">{graph ? graph.timeslices.length : 0}</Chip>
        </div>
        {selected ? (
          <div className="rounded-lg border border-white/10 bg-white/5 p-3 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium uppercase tracking-wider text-zinc-500">已选节点</span>
              <span className="text-[10px] bg-white/10 px-1.5 py-0.5 rounded text-zinc-300">{selected.kind}</span>
            </div>
            <p className="font-medium text-white text-base">{selected.label}</p>
            <p className="text-xs text-zinc-400 leading-relaxed">{selected.detail || "暂无描述"}</p>
            <div className="pt-1">
               <span className="text-[10px] text-zinc-500 font-mono">TIME: {selected.time ?? "N/A"}</span>
            </div>
            {selected.kind === "segment" ? (
              <div className="mt-2 pt-2 border-t border-white/10 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs uppercase tracking-wider text-zinc-500">视频片段</span>
                  <span className="text-[10px] text-zinc-500 font-mono">{formatSegmentRange(selected)}</span>
                </div>
                {segmentClip ? (
                  <video
                    key={segmentClip}
                    controls
                    preload="none"
                    className="w-full rounded-md border border-white/10 bg-black/40"
                    src={segmentClip}
                  />
                ) : (
                  <p className="text-[11px] text-zinc-500">暂无片段（缺少分段时间或视频源不可用）。</p>
                )}
              </div>
            ) : null}
            {selected.kind === "event" ? (
              <div className="mt-2 pt-2 border-t border-white/10 space-y-2">
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs uppercase tracking-wider text-zinc-500">事件片段</span>
                    <span className="text-[10px] text-zinc-500 font-mono">{eventSegment ? formatSegmentRange(eventSegment) : "n/a"}</span>
                  </div>
                  {eventClip ? (
                    <video
                      key={eventClip}
                      controls
                      preload="none"
                      className="w-full rounded-md border border-white/10 bg-black/40"
                      src={eventClip}
                    />
                  ) : (
                    <p className="text-[11px] text-zinc-500">暂无片段（缺少 SUMMARIZES 或 segment_id）。</p>
                  )}
                </div>
                {eventPeople.length ? (
                  <div className="space-y-2 pt-2 border-t border-white/10">
                    <div className="flex items-center justify-between">
                      <span className="text-xs uppercase tracking-wider text-zinc-500">事件参与者</span>
                      <span className="text-[10px] text-zinc-500">{eventPeople.length} 位</span>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {eventPeople.map(person => {
                        const snap = getEntityMediaSnapshot(entityMedia, person.id)
                        const faceSample = pickNearestFaceSample({ samples: snap.faces, time: eventAnchorTime })
                        return (
                          <div key={person.id} className="flex items-center gap-2 rounded-md border border-white/10 bg-black/20 px-2 py-1.5">
                            <div className="h-8 w-8 overflow-hidden rounded-md border border-white/10 bg-black/40">
                              {snap.isLoadingFaces ? (
                                <div className="flex h-full w-full items-center justify-center text-[10px] text-zinc-500">loading</div>
                              ) : faceSample ? (
                                <img src={faceSample.imageUrl} alt={person.label} className="h-full w-full object-cover" />
                              ) : (
                                <div className="flex h-full w-full items-center justify-center text-[10px] text-zinc-500">no face</div>
                              )}
                            </div>
                            <div>
                              <p className="text-xs text-zinc-200">{person.label}</p>
                              <p className="text-[10px] text-zinc-500">{person.id}</p>
                            </div>
                          </div>
                        )
                      })}
                    </div>
                  </div>
                ) : null}
                <div className="flex items-center justify-between">
                  <span className="text-xs uppercase tracking-wider text-zinc-500">对话转写</span>
                  <span className="text-[10px] text-zinc-500">{sortedUtterances.length} 条</span>
                </div>
                {sortedUtterances.length ? (
                  <div className="space-y-3">
                    {sortedUtterances.map(item => {
                      const speakerInfo = resolveSpeakerInfo({
                        utterance: item,
                        speakerMap: utteranceSpeakers,
                        graph,
                        tenantId
                      })
                      const speakerNode = speakerInfo.speakerId ? graph?.nodes.find(n => n.id === speakerInfo.speakerId) : null
                      const speakerLabel = speakerNode?.label || speakerInfo.speakerLabel
                      const speakerMedia = speakerInfo.speakerId ? getEntityMediaSnapshot(entityMedia, speakerInfo.speakerId) : emptyEntityMedia()
                      const faceSample = pickNearestFaceSample({ samples: speakerMedia.faces, time: getUtteranceTime(item) })
                      const utteranceVoiceEvidence = pickUtteranceVoiceEvidence({ utterance: item, evidences: eventEvidences, segment: eventSegment })
                      const utteranceVoiceUrl = utteranceVoiceEvidence ? buildVoiceEvidenceUrl({ evidence: utteranceVoiceEvidence, apiBase }) : null
                      const voiceSample = pickVoiceSample({ utterance: item, samples: speakerMedia.voices })

                      return (
                        <div key={item.id} className="rounded-md border border-white/10 bg-black/20 px-2 py-2">
                          <div className="flex gap-3">
                            <div className="h-12 w-12 shrink-0 overflow-hidden rounded-md border border-white/10 bg-black/40">
                              {speakerMedia.isLoadingFaces ? (
                                <div className="flex h-full w-full items-center justify-center text-[10px] text-zinc-500">loading</div>
                              ) : faceSample ? (
                                <img src={faceSample.imageUrl} alt={faceSample.label} className="h-full w-full object-cover" />
                              ) : (
                                <div className="flex h-full w-full items-center justify-center text-[10px] text-zinc-500">no face</div>
                              )}
                            </div>
                            <div className="flex-1 space-y-1">
                              <div className="flex items-center justify-between text-[11px] text-zinc-400">
                                <div className="flex items-center gap-2">
                                  <span className="font-medium text-zinc-200">{speakerLabel}</span>
                                  {speakerInfo.speakerTag ? (
                                    <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-mono text-zinc-400">{speakerInfo.speakerTag}</span>
                                  ) : null}
                                </div>
                                <span className="font-mono">{formatUtteranceMeta(item)}</span>
                              </div>
                              <p className="text-xs text-zinc-200 leading-relaxed">{item.detail || item.label}</p>
                              {speakerInfo.isFallback ? (
                                <p className="text-[10px] text-amber-300/80">未绑定人物实体（后端未生成 SPOKEN_BY 或人物合并尚未写入）。</p>
                              ) : null}
                              {utteranceVoiceUrl ? (
                                <audio controls preload="none" src={utteranceVoiceUrl} className="mt-1 w-full" />
                              ) : speakerMedia.isLoadingVoices ? (
                                <p className="text-[10px] text-zinc-500">加载音频中...</p>
                              ) : voiceSample ? (
                                <audio controls preload="none" src={voiceSample.audioUrl} className="mt-1 w-full" />
                              ) : (
                                <p className="text-[10px] text-zinc-500">无可用音频样本（未写入 voice evidence 或未关联 speaker）。</p>
                              )}
                            </div>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                ) : (
                  <p className="text-[11px] text-zinc-500">暂无转写（检查 ASR/diarization 是否开启）。</p>
                )}
                {eventEvidences.length ? (
                  <p className="text-[11px] text-zinc-600">证据节点 {eventEvidences.length} 个</p>
                ) : null}
              </div>
            ) : null}
            {selected.kind === "entity" ? (
              <div className="mt-2 pt-2 border-t border-white/10 space-y-3">
                {selected.id.startsWith("face_") ? (
                  <p className="text-[11px] text-zinc-500">
                    提示：语音样本通常挂在 <span className="font-mono">person::{tenantId}::voice_*</span> 或人物实体上，face 实体可能没有 voice evidence。
                  </p>
                ) : null}
                <EntityFaceSamples
                  samples={entitySnapshot.faces}
                  isLoading={entitySnapshot.isLoadingFaces}
                  error={entitySnapshot.faceError}
                />
                <EntityVoiceSamples
                  samples={entitySnapshot.voices}
                  isLoading={entitySnapshot.isLoadingVoices}
                  error={entitySnapshot.voiceError}
                />
              </div>
            ) : null}
          </div>
        ) : (
          <div className="flex h-20 items-center justify-center rounded-lg border border-dashed border-white/10 bg-white/5">
            <span className="text-xs text-zinc-500">点击图谱节点查看详情</span>
          </div>
        )}
      </CardBody>
    </Card>
  )
}

export default App

type EntityMediaSnapshot = {
  faces: FaceSample[]
  voices: VoiceSample[]
  isLoadingFaces: boolean
  isLoadingVoices: boolean
  faceError: string
  voiceError: string
}

function emptyEntityMedia(): EntityMediaSnapshot {
  return {
    faces: [],
    voices: [],
    isLoadingFaces: false,
    isLoadingVoices: false,
    faceError: "",
    voiceError: ""
  }
}

function getEntityMediaSnapshot(entityMedia: Record<string, EntityMediaSnapshot>, entityId: string) {
  if (!entityId) return emptyEntityMedia()
  return entityMedia[entityId] || emptyEntityMedia()
}

function buildUtteranceSpeakerMap(graph: GraphPayload | null) {
  const map = new Map<string, string[]>()
  if (!graph) return map
  graph.edges.forEach(edge => {
    if (edge.label !== "SPOKEN_BY") return
    if (!edge.source || !edge.target) return
    const list = map.get(edge.source) || []
    if (!list.includes(edge.target)) list.push(edge.target)
    map.set(edge.source, list)
  })
  return map
}

function pickSpeakerIdByTag({
  speakerIds,
  graph,
  tenantId,
  speakerTag
}: {
  speakerIds: string[]
  graph: GraphPayload | null
  tenantId: string
  speakerTag: string | null
}) {
  if (!speakerTag) return ""
  const expectedId = buildPersonEntityId(tenantId, speakerTag)
  const direct = speakerIds.find(id => id === expectedId || id.endsWith(`::${speakerTag}`))
  if (direct) return direct
  for (const id of speakerIds) {
    const node = graph?.nodes.find(n => n.id === id)
    const meta = node?.metadata && typeof node.metadata === "object" ? (node.metadata as any) : {}
    const label = meta.cluster_label || meta.manual_name || node?.label || ""
    if (normalizeSpeakerTag(label) === speakerTag) return id
  }
  return ""
}

function resolveSpeakerInfo({
  utterance,
  speakerMap,
  graph,
  tenantId
}: {
  utterance: GraphNode
  speakerMap: Map<string, string[]>
  graph: GraphPayload | null
  tenantId: string
}) {
  const tag = normalizeSpeakerTag(getUtteranceSpeakerTag(utterance))
  const speakerIds = speakerMap.get(utterance.id) || []
  const matched = pickSpeakerIdByTag({ speakerIds, graph, tenantId, speakerTag: tag })
  const primary = matched || speakerIds[0] || ""
  if (primary) {
    const speakerNode = graph?.nodes.find(n => n.id === primary)
    return {
      speakerId: primary,
      speakerLabel: speakerNode?.label || primary,
      speakerTag: tag,
      isFallback: false
    }
  }
  if (!tag) {
    return {
      speakerId: "",
      speakerLabel: "未知说话人",
      speakerTag: "",
      isFallback: true
    }
  }
  const pid = buildPersonEntityId(tenantId, tag)
  return {
    speakerId: pid,
    speakerLabel: tag,
    speakerTag: tag,
    isFallback: true
  }
}

function getUtteranceTime(node: GraphNode) {
  const range = getUtteranceRange(node)
  return range.start
}

function pickNearestFaceSample({ samples, time }: { samples: FaceSample[]; time: number | null }) {
  if (!samples.length) return null
  if (time === null) return samples[0]
  let best = samples[0]
  let bestDelta = Number.POSITIVE_INFINITY
  for (const sample of samples) {
    if (typeof sample.time !== "number") continue
    const delta = Math.abs(sample.time - time)
    if (delta < bestDelta) {
      bestDelta = delta
      best = sample
    }
  }
  return best
}

function pickVoiceSample({ utterance, samples }: { utterance: GraphNode; samples: VoiceSample[] }) {
  if (!samples.length) return null
  const range = getUtteranceRange(utterance)
  const utterStart = range.start
  const utterEnd = range.end ?? range.start
  if (utterStart !== null) {
    const byTime = samples.find(sample => {
      const s = typeof sample.start === "number" ? sample.start : null
      const e = typeof sample.end === "number" ? sample.end : s
      if (s === null) return false
      if (utterEnd === null) return Math.abs(s - utterStart) < 0.25
      return !(e < utterStart || s > utterEnd)
    })
    if (byTime) return byTime
  }
  const utterTextRaw = String(utterance.detail || utterance.label || "").trim()
  const utterText = utterTextRaw.toLowerCase()
  if (utterText) {
    const direct = samples.find(sample => {
      const text = String(sample.text || "").toLowerCase()
      return text && (text.includes(utterText) || utterText.includes(text))
    })
    if (direct) return direct
  }
  if (utterStart === null) return samples[0]
  let best = samples[0]
  let bestDelta = Number.POSITIVE_INFINITY
  for (const sample of samples) {
    const start = typeof sample.start === "number" ? sample.start : null
    const end = typeof sample.end === "number" ? sample.end : null
    if (start !== null && end !== null && utterStart >= start && utterStart <= end) {
      return sample
    }
    if (start !== null) {
      const delta = Math.abs(start - utterStart)
      if (delta < bestDelta) {
        bestDelta = delta
        best = sample
      }
    }
  }
  return best
}

function pickUtteranceVoiceEvidence({
  utterance,
  evidences,
  segment
}: {
  utterance: GraphNode
  evidences: GraphNode[]
  segment: GraphNode | null
}) {
  const voiceEvidences = evidences.filter(isVoiceEvidence)
  if (!voiceEvidences.length) return null
  const utteranceId = utterance.id
  const direct = voiceEvidences.find(ev => {
    const meta = ev.metadata && typeof ev.metadata === "object" ? (ev.metadata as any) : {}
    return String(meta.utterance_id || "") === utteranceId
  })
  if (direct) return direct
  const range = getUtteranceRange(utterance)
  const utterStart = range.start
  const utterEnd = range.end ?? range.start
  const utterTag = normalizeSpeakerTag(getUtteranceSpeakerTag(utterance))
  let best: GraphNode | null = null
  let bestScore = Number.NEGATIVE_INFINITY
  for (const ev of voiceEvidences) {
    const audio = resolveEvidenceAudioRange({ evidence: ev, segment })
    if (utterTag && audio.speakerTag && utterTag !== audio.speakerTag) continue
    if (audio.start === null) continue
    const evStart = audio.start
    const evEnd = audio.end ?? evStart
    if (utterStart === null) return ev
    const overlap = Math.min(utterEnd ?? utterStart, evEnd) - Math.max(utterStart, evStart)
    if (overlap < -0.25) continue
    if (overlap > bestScore) {
      bestScore = overlap
      best = ev
    }
  }
  return best
}

function resolveEvidenceAudioRange({
  evidence,
  segment
}: {
  evidence: GraphNode
  segment: GraphNode | null
}) {
  const meta = evidence.metadata && typeof evidence.metadata === "object" ? (evidence.metadata as any) : {}
  const extras = meta.extras && typeof meta.extras === "object" ? meta.extras : {}
  const segmentMeta = segment?.metadata && typeof segment.metadata === "object" ? (segment.metadata as any) : {}
  const segmentStart = coerceNumber(segmentMeta.t_media_start ?? segment?.time)
  const segmentEnd = coerceNumber(segmentMeta.t_media_end)
  const offset = coerceNumber(meta.offset_in_segment)
  const startRaw = coerceNumber(extras.start_time ?? meta.start_time ?? offset)
  const endRaw = coerceNumber(extras.end_time ?? meta.end_time)
  const start = resolveEvidenceMediaTime({ offset: startRaw, segmentStart, segmentEnd })
  const end = resolveEvidenceMediaTime({ offset: endRaw, segmentStart, segmentEnd })
  const speakerTag = normalizeSpeakerTag(extras.voice_tag ?? extras.speaker_id ?? meta.voice_tag ?? meta.speaker_id)
  return {
    start,
    end: end ?? start,
    speakerTag
  }
}

function isVoiceEvidence(node: GraphNode) {
  if (!node || node.kind !== "evidence") return false
  const meta = node.metadata && typeof node.metadata === "object" ? (node.metadata as any) : {}
  const subtype = String(meta.subtype || meta.modality || "").toLowerCase()
  return subtype === "voice" || subtype === "audio"
}

function buildVoiceEvidenceUrl({ evidence, apiBase }: { evidence: GraphNode; apiBase: string }) {
  if (!evidence?.id) return ""
  return `${apiBase}/media/voices/${encodeURIComponent(evidence.id)}.wav`
}

function getUtteranceRange(node: GraphNode): { start: number | null; end: number | null } {
  const meta = node.metadata && typeof node.metadata === "object" ? (node.metadata as any) : {}
  const start = typeof meta.t_media_start === "number" ? meta.t_media_start : typeof node.time === "number" ? node.time : null
  const end = typeof meta.t_media_end === "number" ? meta.t_media_end : null
  return { start, end }
}

function resolveSegmentAnchorTime({ segment, fallback }: { segment: GraphNode | null; fallback: number | null }) {
  if (!segment) return fallback
  const meta = segment.metadata && typeof segment.metadata === "object" ? (segment.metadata as any) : {}
  const start = typeof meta.t_media_start === "number" ? meta.t_media_start : typeof segment.time === "number" ? segment.time : null
  const end = typeof meta.t_media_end === "number" ? meta.t_media_end : null
  if (start !== null && end !== null) return (start + end) / 2
  if (start !== null) return start
  return fallback
}

function buildSegmentClipUrl({ node, apiBase }: { node: GraphNode; apiBase: string }) {
  const meta = node.metadata && typeof node.metadata === "object" ? (node.metadata as any) : {}
  const start = typeof meta.t_media_start === "number" ? meta.t_media_start : typeof node.time === "number" ? node.time : null
  const end = typeof meta.t_media_end === "number" ? meta.t_media_end : null
  if (start === null || end === null || end <= start) return null
  const clippedEnd = Math.min(end, start + 120)
  const qs = new URLSearchParams({
    start: start.toFixed(3),
    end: clippedEnd.toFixed(3)
  })
  return `${apiBase}/media/segments/${encodeURIComponent(node.id)}.mp4?${qs.toString()}`
}

function formatSegmentRange(node: GraphNode) {
  const meta = node.metadata && typeof node.metadata === "object" ? (node.metadata as any) : {}
  const start = typeof meta.t_media_start === "number" ? meta.t_media_start : typeof node.time === "number" ? node.time : null
  const end = typeof meta.t_media_end === "number" ? meta.t_media_end : null
  if (start === null && end === null) return "n/a"
  if (start !== null && end !== null) return `${start.toFixed(1)}s-${end.toFixed(1)}s`
  if (start !== null) return `${start.toFixed(1)}s`
  return "n/a"
}

function extractRelatedNodes({
  graph,
  eventId,
  kind
}: {
  graph: GraphPayload | null
  eventId: string
  kind: GraphNode["kind"]
}) {
  if (!graph || !eventId) return []
  const targets = new Set(
    graph.edges.filter(edge => edge.source === eventId).map(edge => edge.target)
  )
  return graph.nodes.filter(node => node.kind === kind && targets.has(node.id))
}

function formatUtteranceMeta(node: GraphNode) {
  const meta = node.metadata && typeof node.metadata === "object" ? (node.metadata as any) : {}
  const time = typeof meta.t_media_start === "number" ? `${meta.t_media_start.toFixed(1)}s` : ""
  const speaker = meta.speaker_track_id || meta.speaker_id || meta.speaker || meta.voice_id
  const parts = [time, speaker ? `speaker:${speaker}` : ""].filter(Boolean)
  return parts.join(" · ")
}

function resolveEventSegment({ graph, eventId }: { graph: GraphPayload | null; eventId: string }) {
  if (!graph || !eventId) return null
  const edge = graph.edges.find(e => e.source === eventId && e.label === "SUMMARIZES")
  if (edge) {
    const seg = graph.nodes.find(n => n.id === edge.target && n.kind === "segment")
    if (seg) return seg
  }
  const eventNode = graph.nodes.find(n => n.id === eventId)
  const meta = eventNode?.metadata && typeof eventNode.metadata === "object" ? (eventNode.metadata as any) : {}
  const segId = String(meta.segment_id || meta.segmentId || "").trim()
  if (!segId) return null
  return graph.nodes.find(n => n.id === segId && n.kind === "segment") || null
}

function isLikelyPersonEntity(node: GraphNode) {
  if (!node || node.kind !== "entity") return false
  if (node.id.startsWith("face_") || node.id.startsWith("person::")) return true
  const meta = node.metadata && typeof node.metadata === "object" ? (node.metadata as any) : {}
  const type = String(meta.type || meta.entity_type || "").toUpperCase()
  return type === "PERSON"
}
