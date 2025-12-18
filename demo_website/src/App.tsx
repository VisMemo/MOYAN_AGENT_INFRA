import { Card, CardBody, CardHeader, Chip, Divider, Spacer } from "@nextui-org/react"
import { ChatPanel } from "./components/chat-panel"
import { EntityFaceSamples } from "./components/entity-face-samples"
import { GraphCanvas } from "./components/graph/graph-canvas"
import { TimelineLegend } from "./components/graph/timeline-legend"
import { JobStatus } from "./components/job-status"
import { UploadPanel } from "./components/upload-panel"
import { useDemoController } from "./hooks/use-demo-controller"
import { FaceSample, GraphNode, GraphPayload } from "./lib/types"

function App() {
  const {
    upload,
    job,
    graph,
    questions,
    selectedNode,
    selectedNodeId,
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
  } = useDemoController()

  const nodeDetail = selectedNode()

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
              upload={upload}
              isUploading={isUploading}
              isJobRunning={job.status === "running"}
            />
            <JobStatus
              job={job}
              isPolling={isPolling}
              onRefreshGraph={refreshGraph}
              isFetchingGraph={isFetchingGraph}
              isExpanding={isExpanding}
            />
            <InfoPanel
              graph={graph}
              selected={nodeDetail}
              jobId={job.jobId}
              faceSamples={faceSamples}
              isLoadingFaceSamples={isLoadingFaceSamples}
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
          <ChatPanel questions={questions} onAsk={ask} selected={nodeDetail} />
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
  jobId,
  faceSamples,
  isLoadingFaceSamples
}: {
  graph: GraphPayload | null
  selected: GraphNode | null
  jobId?: string
  faceSamples: FaceSample[]
  isLoadingFaceSamples: boolean
}) {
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
            {selected.kind === "entity" && isPersonEntity({ node: selected }) ? (
              <div className="mt-2 pt-2 border-t border-white/10 space-y-2">
                <EntityFaceSamples samples={faceSamples} isLoading={isLoadingFaceSamples} />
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

function isPersonEntity({ node }: { node: GraphNode }) {
  if (!node) return false
  if (node.id.startsWith("person::")) return true
  const meta = node.metadata || {}
  const typeVal = String((meta as any).type || "")
  if (typeVal.toUpperCase() === "PERSON") return true
  return false
}
