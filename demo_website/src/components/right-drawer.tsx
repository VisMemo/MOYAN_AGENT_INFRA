import { useState } from "react"
import { Chip, Divider } from "@nextui-org/react"
import { EntityEquivalence, GraphNode, GraphPayload, SemanticSummary, FaceSample, VoiceSample } from "../lib/types"

type EntityMediaSnapshot = {
  faces: FaceSample[]
  voices: VoiceSample[]
  isLoadingFaces: boolean
  isLoadingVoices: boolean
  faceError: string
  voiceError: string
}

interface RightDrawerProps {
  isOpen: boolean
  onClose: () => void
  // Graph data
  graph: GraphPayload | null
  selectedNode: GraphNode | null
  onSelectNode: (id: string) => void
  // Entity media
  entityMedia: Record<string, EntityMediaSnapshot>
  // Semantic data
  equivalences: EntityEquivalence[]
  semanticSummary: SemanticSummary
  // Config
  apiBase: string
  tenantId: string
}

type Tab = "node" | "timeline" | "entities" | "facts"

export function RightDrawer({
  isOpen,
  onClose,
  graph,
  selectedNode,
  onSelectNode,
  entityMedia,
  equivalences,
  semanticSummary,
  apiBase,
  tenantId
}: RightDrawerProps) {
  const [activeTab, setActiveTab] = useState<Tab>("node")

  // Build semantic timeline from graph events
  const semanticTimeline = graph?.nodes
    .filter(n => n.kind === "event")
    .sort((a, b) => (a.time ?? 0) - (b.time ?? 0))
    .slice(0, 50) || []

  const tabs: { id: Tab; label: string; icon: string; count?: number }[] = [
    { id: "node", label: "节点", icon: "◉" },
    { id: "timeline", label: "时间线", icon: "◷", count: semanticTimeline.length },
    { id: "entities", label: "实体", icon: "◈", count: equivalences.length },
    { id: "facts", label: "事实", icon: "◆", count: semanticSummary.episodic.length + semanticSummary.semantic.length }
  ]

  return (
    <>
      {/* Backdrop for mobile */}
      {isOpen && (
        <div
          className="fixed inset-0 bg-black/40 z-40 lg:hidden"
          onClick={onClose}
        />
      )}

      {/* Drawer */}
      <aside
        className={`fixed top-[var(--header-height)] bottom-[var(--timeline-height)] right-0 w-[var(--drawer-width)] z-50 glass-panel border-l border-white/5 drawer-right ${
          isOpen ? "open" : ""
        }`}
      >
        <div className="h-full flex flex-col">
          {/* Drawer header with tabs */}
          <div className="flex items-center justify-between px-4 py-2 border-b border-white/5">
            <div className="flex items-center gap-1">
              {tabs.map(tab => (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all flex items-center gap-1.5 ${
                    activeTab === tab.id
                      ? "bg-violet-500/20 text-violet-300 border border-violet-500/30"
                      : "text-zinc-500 hover:text-zinc-300 hover:bg-white/5"
                  }`}
                >
                  <span>{tab.icon}</span>
                  {tab.label}
                  {tab.count !== undefined && tab.count > 0 && (
                    <span className="text-[10px] font-mono bg-white/10 px-1 rounded">{tab.count}</span>
                  )}
                </button>
              ))}
            </div>
            <button
              onClick={onClose}
              className="lg:hidden text-zinc-500 hover:text-white p-1 rounded"
            >
              <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
              </svg>
            </button>
          </div>

          {/* Tab content */}
          <div className="flex-1 overflow-y-auto">
            {activeTab === "node" && (
              <NodeInspector
                node={selectedNode}
                graph={graph}
                entityMedia={entityMedia}
                equivalences={equivalences}
                apiBase={apiBase}
                tenantId={tenantId}
              />
            )}
            {activeTab === "timeline" && (
              <SemanticTimeline
                events={semanticTimeline}
                selectedId={selectedNode?.id}
                onSelect={onSelectNode}
                equivalences={equivalences}
              />
            )}
            {activeTab === "entities" && (
              <EntityMappings
                equivalences={equivalences}
                entityMedia={entityMedia}
                onSelect={onSelectNode}
                apiBase={apiBase}
              />
            )}
            {activeTab === "facts" && (
              <KnowledgeFacts
                episodic={semanticSummary.episodic}
                semantic={semanticSummary.semantic}
              />
            )}
          </div>
        </div>
      </aside>
    </>
  )
}

// ============ Node Inspector Tab ============
function NodeInspector({
  node,
  graph,
  entityMedia,
  equivalences,
  apiBase,
  tenantId
}: {
  node: GraphNode | null
  graph: GraphPayload | null
  entityMedia: Record<string, EntityMediaSnapshot>
  equivalences: EntityEquivalence[]
  apiBase: string
  tenantId: string
}) {
  if (!node) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="text-center space-y-2 px-8">
          <div className="w-12 h-12 mx-auto rounded-full bg-white/5 border border-white/10 flex items-center justify-center">
            <svg className="w-6 h-6 text-zinc-600" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M15 15l-2 5L9 9l11 4-5 2zm0 0l5 5M7.188 2.239l.777 2.897M5.136 7.965l-2.898-.777M13.95 4.05l-2.122 2.122m-5.657 5.656l-2.12 2.122" />
            </svg>
          </div>
          <p className="text-sm text-zinc-500">点击图谱中的节点查看详情</p>
          <p className="text-[10px] text-zinc-600">支持 Event、Entity、Segment、Place 节点</p>
        </div>
      </div>
    )
  }

  const resolveEntityName = (entityId: string): string | null => {
    const eq = equivalences.find(e => e.sourceId === entityId && (e.status === "approved" || e.status === "pending"))
    return eq?.targetName || null
  }

  // Extract VLM fields
  const meta = (node.metadata && typeof node.metadata === "object") ? node.metadata as Record<string, any> : {}
  const eventType = node.eventType || meta.event_type
  const action = node.action || meta.action
  const actorId = node.actorId || meta.actor_id || meta.actor_tag
  const hasVlmTags = eventType || action || actorId

  return (
    <div className="p-4 space-y-4">
      {/* Node header */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <NodeKindBadge kind={node.kind} />
          <span className="text-[10px] font-mono text-zinc-600">{node.id.slice(0, 24)}...</span>
        </div>
        <h3 className="text-lg font-medium text-white leading-tight">
          {node.kind === "entity" && resolveEntityName(node.id) ? (
            <>
              {resolveEntityName(node.id)}
              <span className="text-xs text-zinc-500 font-mono ml-2">({node.label})</span>
            </>
          ) : (
            node.label
          )}
        </h3>
        {node.detail && (
          <p className="text-sm text-zinc-400 leading-relaxed">{node.detail}</p>
        )}
      </div>

      {/* VLM Semantic Tags */}
      {node.kind === "event" && (
        <div className="space-y-2">
          <span className="text-[10px] uppercase tracking-wider text-zinc-500 font-medium">VLM 语义标签</span>
          {hasVlmTags ? (
            <div className="flex flex-wrap gap-2">
              {eventType && (
                <span 
                  title="VLM 识别的事件类型"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-violet-500/15 text-violet-300 text-xs font-medium border border-violet-500/30"
                >
                  <span className="text-violet-400">🏷️</span>
                  {eventType}
                </span>
              )}
              {action && (
                <span 
                  title="VLM 识别的动作"
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-amber-500/15 text-amber-300 text-xs font-medium border border-amber-500/30"
                >
                  <span className="text-amber-400">⚡</span>
                  {action}
                </span>
              )}
              {actorId && (
                <span 
                  title={`参与者 ID: ${actorId}`}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-blue-500/15 text-blue-300 text-xs font-medium border border-blue-500/30"
                >
                  <span className="text-blue-400">👤</span>
                  {resolveEntityName(String(actorId)) || actorId}
                </span>
              )}
            </div>
          ) : (
            <div className="bg-zinc-800/50 rounded-lg px-3 py-2 text-xs text-zinc-500 italic">
              未检测到 VLM 语义标签（event_type / action / actor_id）
            </div>
          )}
        </div>
      )}

      {/* Debug: Event raw summary (from backend) */}
      {node.kind === "event" && (
        <div className="space-y-2">
          <button
            onClick={() => {
              const details = document.getElementById(`debug-${node.id}`)
              if (details) details.classList.toggle("hidden")
            }}
            className="text-[10px] uppercase tracking-wider text-zinc-600 font-medium hover:text-zinc-400 cursor-pointer flex items-center gap-1"
          >
            <span>🔍 调试信息</span>
            <span className="text-zinc-700">(点击展开)</span>
          </button>
          <div id={`debug-${node.id}`} className="hidden">
            <div className="bg-zinc-900/80 rounded-lg p-3 text-[10px] font-mono space-y-2 border border-zinc-800 max-h-48 overflow-y-auto">
              <div className="text-zinc-500">
                <span className="text-zinc-400">summary:</span>{" "}
                <span className="text-cyan-300">{meta.summary || node.detail || "(空)"}</span>
              </div>
              <div className="text-zinc-500">
                <span className="text-zinc-400">event_type:</span>{" "}
                <span className="text-violet-300">{eventType || meta.event_type || "(无)"}</span>
              </div>
              <div className="text-zinc-500">
                <span className="text-zinc-400">action:</span>{" "}
                <span className="text-amber-300">{action || meta.action || "(无)"}</span>
              </div>
              <div className="text-zinc-500">
                <span className="text-zinc-400">actor_id:</span>{" "}
                <span className="text-blue-300">{actorId || meta.actor_id || meta.actor_tag || "(无)"}</span>
              </div>
              <div className="text-zinc-500">
                <span className="text-zinc-400">source:</span>{" "}
                <span className="text-emerald-300">{meta.source || "(无)"}</span>
              </div>
              {meta.segment_id && (
                <div className="text-zinc-500">
                  <span className="text-zinc-400">segment_id:</span>{" "}
                  <span className="text-zinc-300">{meta.segment_id}</span>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Entity equivalence hint */}
      {node.kind === "entity" && resolveEntityName(node.id) && (
        <div className="bg-emerald-500/10 border border-emerald-500/30 rounded-lg px-3 py-2">
          <span className="text-xs text-emerald-400">✓ 已识别身份: {resolveEntityName(node.id)}</span>
        </div>
      )}

      {/* Time info */}
      {node.time !== null && (
        <div className="flex items-center gap-2 text-xs">
          <span className="text-zinc-500">时间戳:</span>
          <span className="font-mono text-cyan-400">{formatTime(node.time)}</span>
        </div>
      )}

      {/* Video clip for segment nodes */}
      {node.kind === "segment" && (
        <SegmentClip node={node} apiBase={apiBase} />
      )}

      {/* Entity face samples */}
      {node.kind === "entity" && (
        <EntityMediaPreview
          entityId={node.id}
          entityMedia={entityMedia[node.id]}
        />
      )}

      {/* Raw metadata (collapsible) */}
      <MetadataSection metadata={node.metadata} />
    </div>
  )
}

// ============ Semantic Timeline Tab ============
function SemanticTimeline({
  events,
  selectedId,
  onSelect,
  equivalences
}: {
  events: GraphNode[]
  selectedId?: string
  onSelect: (id: string) => void
  equivalences: EntityEquivalence[]
}) {
  const resolveEntityName = (entityId: string): string | null => {
    const eq = equivalences.find(e => e.sourceId === entityId && (e.status === "approved" || e.status === "pending"))
    return eq?.targetName || null
  }

  if (!events.length) {
    return (
      <div className="h-full flex items-center justify-center">
        <p className="text-sm text-zinc-500">暂无事件数据</p>
      </div>
    )
  }

  return (
    <div className="p-4 space-y-2">
      <div className="flex items-center justify-between mb-2">
        <span className="text-[10px] uppercase tracking-wider text-zinc-500">语义时间线</span>
        <span className="text-[10px] text-zinc-600">{events.length} 事件</span>
      </div>
      <div className="space-y-2">
        {events.map((event, idx) => {
          const meta = (event.metadata && typeof event.metadata === "object") ? event.metadata as Record<string, any> : {}
          const eventType = event.eventType || meta.event_type
          const action = event.action || meta.action
          const actorId = event.actorId || meta.actor_id || meta.actor_tag
          const isSelected = event.id === selectedId

          return (
            <button
              key={event.id}
              onClick={() => onSelect(event.id)}
              className={`w-full text-left p-3 rounded-lg transition-all animate-fade-in-up ${
                isSelected
                  ? "bg-violet-500/15 border border-violet-500/40"
                  : "bg-white/5 border border-white/5 hover:bg-white/10 hover:border-white/10"
              }`}
              style={{ animationDelay: `${Math.min(idx * 30, 300)}ms` }}
            >
              <div className="flex items-start gap-3">
                {/* Timeline indicator */}
                <div className="flex flex-col items-center">
                  <div className={`w-2.5 h-2.5 rounded-full ${isSelected ? "bg-violet-400" : "bg-cyan-400"}`} />
                  {idx < events.length - 1 && (
                    <div className="w-0.5 h-full min-h-[24px] bg-white/10 mt-1" />
                  )}
                </div>

                {/* Content */}
                <div className="flex-1 min-w-0 space-y-1.5">
                  <div className="flex items-center gap-2">
                    {event.time !== null && (
                      <span className="text-[10px] font-mono text-cyan-400">{formatTime(event.time)}</span>
                    )}
                    {eventType && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-violet-500/20 text-violet-300 border border-violet-500/30">
                        {eventType}
                      </span>
                    )}
                    {action && (
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 border border-amber-500/30">
                        {action}
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-zinc-300 leading-relaxed line-clamp-2">
                    {event.detail || event.label}
                  </p>
                  {actorId && (
                    <div className="flex items-center gap-1 text-[10px] text-zinc-500">
                      <span>👤</span>
                      <span>{resolveEntityName(String(actorId)) || actorId}</span>
                    </div>
                  )}
                </div>
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}

// ============ Entity Mappings Tab ============
function EntityMappings({
  equivalences,
  entityMedia,
  onSelect,
  apiBase
}: {
  equivalences: EntityEquivalence[]
  entityMedia: Record<string, EntityMediaSnapshot>
  onSelect: (id: string) => void
  apiBase: string
}) {
  const approved = equivalences.filter(e => e.status === "approved")
  const pending = equivalences.filter(e => e.status === "pending")

  if (!equivalences.length) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="text-center space-y-2 px-8">
          <p className="text-sm text-zinc-500">暂无实体映射</p>
          <p className="text-[10px] text-zinc-600">VLM 识别的人物/声音等待确认</p>
        </div>
      </div>
    )
  }

  return (
    <div className="p-4 space-y-4">
      {approved.length > 0 && (
        <section className="space-y-2">
          <div className="flex items-center gap-2">
            <span className="text-[10px] uppercase tracking-wider text-emerald-400 font-medium">已确认</span>
            <span className="text-[10px] text-zinc-600">{approved.length}</span>
          </div>
          <div className="space-y-2">
            {approved.map(eq => (
              <EquivalenceCard key={eq.id} eq={eq} entityMedia={entityMedia} onSelect={onSelect} />
            ))}
          </div>
        </section>
      )}

      {pending.length > 0 && (
        <section className="space-y-2">
          <div className="flex items-center gap-2">
            <span className="text-[10px] uppercase tracking-wider text-amber-400 font-medium">待确认</span>
            <span className="text-[10px] text-zinc-600">{pending.length}</span>
          </div>
          <div className="space-y-2">
            {pending.map(eq => (
              <EquivalenceCard key={eq.id} eq={eq} entityMedia={entityMedia} onSelect={onSelect} />
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

function EquivalenceCard({
  eq,
  entityMedia,
  onSelect
}: {
  eq: EntityEquivalence
  entityMedia: Record<string, EntityMediaSnapshot>
  onSelect: (id: string) => void
}) {
  const media = entityMedia[eq.sourceId]
  const faceSample = media?.faces?.[0]

  return (
    <button
      onClick={() => onSelect(eq.sourceId)}
      className="w-full flex items-center gap-3 p-3 rounded-lg bg-white/5 border border-white/5 hover:bg-white/10 hover:border-white/10 transition-all text-left"
    >
      {/* Face thumbnail */}
      <div className="w-10 h-10 rounded-lg overflow-hidden bg-zinc-800 border border-white/10 shrink-0">
        {faceSample ? (
          <img src={faceSample.imageUrl} alt="" className="w-full h-full object-cover" />
        ) : (
          <div className="w-full h-full flex items-center justify-center text-zinc-600 text-xs">
            {eq.sourceType === "face" ? "👤" : "🎤"}
          </div>
        )}
      </div>

      {/* Info */}
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2">
          <span className="text-xs font-mono text-zinc-500">{eq.sourceId.slice(0, 12)}...</span>
          <span className="text-zinc-600">→</span>
          <span className="text-sm font-medium text-white">{eq.targetName}</span>
        </div>
        <div className="flex items-center gap-2 mt-1">
          <span className={`text-[10px] px-1.5 py-0.5 rounded ${
            eq.sourceType === "face" ? "bg-blue-500/20 text-blue-300" : "bg-violet-500/20 text-violet-300"
          }`}>
            {eq.sourceType}
          </span>
          {eq.confidence !== null && (
            <span className="text-[10px] text-zinc-500">
              置信度: {(eq.confidence * 100).toFixed(0)}%
            </span>
          )}
        </div>
      </div>

      {/* Status indicator */}
      <div className={`w-2 h-2 rounded-full ${eq.status === "approved" ? "bg-emerald-400" : "bg-amber-400"}`} />
    </button>
  )
}

// ============ Knowledge Facts Tab ============
function KnowledgeFacts({
  episodic,
  semantic
}: {
  episodic: string[]
  semantic: string[]
}) {
  if (!episodic.length && !semantic.length) {
    return (
      <div className="h-full flex items-center justify-center">
        <div className="text-center space-y-2 px-8">
          <p className="text-sm text-zinc-500">暂无知识事实</p>
          <p className="text-[10px] text-zinc-600">VLM 提取的情景/语义事实将在此显示</p>
        </div>
      </div>
    )
  }

  return (
    <div className="p-4 space-y-4">
      {episodic.length > 0 && (
        <section className="space-y-2">
          <div className="flex items-center gap-2">
            <span className="w-3 h-3 rounded bg-cyan-500/30 flex items-center justify-center text-[8px]">E</span>
            <span className="text-[10px] uppercase tracking-wider text-cyan-400 font-medium">情景事实</span>
            <span className="text-[10px] text-zinc-600">{episodic.length}</span>
          </div>
          <div className="space-y-1.5">
            {episodic.map((fact, idx) => (
              <div
                key={idx}
                className="p-2.5 rounded-lg bg-cyan-500/5 border border-cyan-500/20 text-xs text-zinc-300 leading-relaxed animate-fade-in-up"
                style={{ animationDelay: `${idx * 50}ms` }}
              >
                {fact}
              </div>
            ))}
          </div>
        </section>
      )}

      {semantic.length > 0 && (
        <section className="space-y-2">
          <div className="flex items-center gap-2">
            <span className="w-3 h-3 rounded bg-violet-500/30 flex items-center justify-center text-[8px]">S</span>
            <span className="text-[10px] uppercase tracking-wider text-violet-400 font-medium">语义事实</span>
            <span className="text-[10px] text-zinc-600">{semantic.length}</span>
          </div>
          <div className="space-y-1.5">
            {semantic.map((fact, idx) => (
              <div
                key={idx}
                className="p-2.5 rounded-lg bg-violet-500/5 border border-violet-500/20 text-xs text-zinc-300 leading-relaxed animate-fade-in-up"
                style={{ animationDelay: `${idx * 50}ms` }}
              >
                {fact}
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}

// ============ Helper Components ============
function NodeKindBadge({ kind }: { kind: GraphNode["kind"] }) {
  const config = {
    event: { bg: "badge-event", label: "事件" },
    entity: { bg: "badge-entity", label: "实体" },
    segment: { bg: "badge-segment", label: "片段" },
    place: { bg: "badge-place", label: "地点" },
    utterance: { bg: "bg-white/10 text-zinc-300 border-white/20", label: "语句" },
    evidence: { bg: "bg-white/10 text-zinc-300 border-white/20", label: "证据" }
  }[kind] || { bg: "bg-white/10 text-zinc-300 border-white/20", label: kind }

  return (
    <span className={`px-2 py-0.5 rounded text-[10px] font-medium uppercase tracking-wider border ${config.bg}`}>
      {config.label}
    </span>
  )
}

function SegmentClip({ node, apiBase }: { node: GraphNode; apiBase: string }) {
  const meta = (node.metadata && typeof node.metadata === "object") ? node.metadata as Record<string, any> : {}
  const start = typeof meta.t_media_start === "number" ? meta.t_media_start : typeof node.time === "number" ? node.time : null
  const end = typeof meta.t_media_end === "number" ? meta.t_media_end : null

  if (start === null || end === null || end <= start) {
    return (
      <div className="bg-zinc-800/50 rounded-lg px-3 py-2 text-xs text-zinc-500">
        无可用视频片段
      </div>
    )
  }

  const clippedEnd = Math.min(end, start + 120)
  const qs = new URLSearchParams({
    start: start.toFixed(3),
    end: clippedEnd.toFixed(3)
  })
  const clipUrl = `${apiBase}/media/segments/${encodeURIComponent(node.id)}.mp4?${qs.toString()}`

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-wider text-zinc-500">视频片段</span>
        <span className="text-[10px] font-mono text-zinc-500">{start.toFixed(1)}s - {end.toFixed(1)}s</span>
      </div>
      <video
        key={clipUrl}
        controls
        preload="none"
        className="w-full rounded-lg border border-white/10 bg-black/40"
        src={clipUrl}
      />
    </div>
  )
}

function EntityMediaPreview({
  entityId,
  entityMedia
}: {
  entityId: string
  entityMedia?: EntityMediaSnapshot
}) {
  if (!entityMedia) return null

  const { faces, isLoadingFaces } = entityMedia

  if (isLoadingFaces) {
    return (
      <div className="text-xs text-zinc-500">加载人脸样本中...</div>
    )
  }

  if (!faces.length) return null

  return (
    <div className="space-y-2">
      <span className="text-[10px] uppercase tracking-wider text-zinc-500">人脸样本</span>
      <div className="grid grid-cols-4 gap-2">
        {faces.slice(0, 8).map((face, idx) => (
          <div
            key={idx}
            className="aspect-square rounded-lg overflow-hidden border border-white/10 bg-zinc-800"
          >
            <img src={face.imageUrl} alt="" className="w-full h-full object-cover" />
          </div>
        ))}
      </div>
    </div>
  )
}

function MetadataSection({ metadata }: { metadata?: Record<string, unknown> }) {
  const [expanded, setExpanded] = useState(false)

  if (!metadata || Object.keys(metadata).length === 0) return null

  return (
    <div className="pt-3 border-t border-white/5">
      <button
        onClick={() => setExpanded(!expanded)}
        className="w-full flex items-center justify-between text-[10px] uppercase tracking-wider text-zinc-500 font-medium hover:text-zinc-300 transition-colors"
      >
        <span>元数据</span>
        <svg
          className={`w-3 h-3 transition-transform ${expanded ? "rotate-180" : ""}`}
          fill="none"
          stroke="currentColor"
          viewBox="0 0 24 24"
        >
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
        </svg>
      </button>
      {expanded && (
        <pre className="mt-2 p-3 rounded-lg bg-black/30 text-[10px] font-mono text-zinc-400 overflow-x-auto">
          {JSON.stringify(metadata, null, 2)}
        </pre>
      )}
    </div>
  )
}

function formatTime(seconds: number): string {
  const mins = Math.floor(seconds / 60)
  const secs = (seconds % 60).toFixed(1)
  return `${mins}:${secs.padStart(4, "0")}`
}

