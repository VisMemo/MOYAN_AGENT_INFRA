import { useEffect, useState, useCallback } from "react"
import { CompactHeader } from "./components/compact-header"
import { GraphCanvas } from "./components/graph/graph-canvas"
import { LeftDrawer } from "./components/left-drawer"
import { RightDrawer } from "./components/right-drawer"
import { TimelineBar } from "./components/timeline-bar"
import { useDemoController } from "./hooks/use-demo-controller"
import { getDemoConfig } from "./lib/config"
import { FaceSample, VoiceSample } from "./lib/types"

type EntityMediaSnapshot = {
  faces: FaceSample[]
  voices: VoiceSample[]
  isLoadingFaces: boolean
  isLoadingVoices: boolean
  faceError: string
  voiceError: string
}

function App() {
  const {
    upload,
    job,
    graph,
    entityMedia,
    jobProgress,
    quickAnswer,
    // Semantic data
    equivalences,
    semanticSummary,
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
    searchResults,
    handleUpload,
    startJob,
    refreshGraph,
    purgeGraph,
    search,
    runQuickQuestion,
    selectNode
  } = useDemoController()

  const cfg = getDemoConfig()
  const nodeDetail = selectedNode()

  // Drawer state
  const [leftDrawerOpen, setLeftDrawerOpen] = useState(true)
  const [rightDrawerOpen, setRightDrawerOpen] = useState(true)

  // Node visibility filters
  const [visibleKinds, setVisibleKinds] = useState<Set<string>>(
    new Set(["event", "entity", "segment", "place"])
  )

  // Keyboard shortcuts
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      // Cmd/Ctrl + 1: Toggle left drawer
      if ((e.metaKey || e.ctrlKey) && e.key === "1") {
        e.preventDefault()
        setLeftDrawerOpen(prev => !prev)
      }
      // Cmd/Ctrl + 2: Toggle right drawer
      if ((e.metaKey || e.ctrlKey) && e.key === "2") {
        e.preventDefault()
        setRightDrawerOpen(prev => !prev)
      }
      // Escape: Close all drawers
      if (e.key === "Escape") {
        setLeftDrawerOpen(false)
        setRightDrawerOpen(false)
      }
    }

    window.addEventListener("keydown", handleKeyDown)
    return () => window.removeEventListener("keydown", handleKeyDown)
  }, [])

  // Auto-open right drawer when node is selected
  useEffect(() => {
    if (selectedNodeId && !rightDrawerOpen) {
      setRightDrawerOpen(true)
    }
  }, [selectedNodeId])

  const handleToggleKind = useCallback((kind: string) => {
    setVisibleKinds(prev => {
      const next = new Set(prev)
      if (next.has(kind)) {
        next.delete(kind)
      } else {
        next.add(kind)
      }
      return next
    })
  }, [])

  // Filter graph nodes based on visibility
  const filteredGraph = graph ? {
    ...graph,
    nodes: graph.nodes.filter(n => visibleKinds.has(n.kind))
  } : null

  return (
    <div className="h-screen w-screen overflow-hidden bg-[var(--color-bg-primary)]">
      {/* Compact Header */}
      <CompactHeader
        job={job}
        graphNodeCount={graph?.nodes.length ?? 0}
        graphEdgeCount={graph?.edges.length ?? 0}
        isPolling={isPolling}
        leftDrawerOpen={leftDrawerOpen}
        rightDrawerOpen={rightDrawerOpen}
        onToggleLeft={() => setLeftDrawerOpen(prev => !prev)}
        onToggleRight={() => setRightDrawerOpen(prev => !prev)}
      />

      {/* Main content area */}
      <main className="relative h-[calc(100vh-var(--header-height)-var(--timeline-height))]">
        {/* Full-screen Graph Canvas */}
        <div className="absolute inset-0">
          <GraphCanvas
            graph={filteredGraph}
            selectedId={selectedNodeId}
            onSelect={selectNode}
          />
        </div>

        {/* Error overlay */}
        {error && (
          <div className="absolute top-4 left-1/2 -translate-x-1/2 z-40 max-w-md">
            <div className="glass-panel rounded-lg px-4 py-3 border-rose-500/30 bg-rose-500/10">
              <p className="text-sm text-rose-300">{error}</p>
            </div>
          </div>
        )}

        {/* Empty state overlay */}
        {!graph && !isFetchingGraph && (
          <div className="absolute inset-0 flex items-center justify-center pointer-events-none">
            <div className="text-center space-y-4 animate-fade-in-up">
              <div className="w-20 h-20 mx-auto rounded-2xl bg-gradient-to-br from-cyan-500/20 to-violet-500/20 border border-white/10 flex items-center justify-center">
                <svg className="w-10 h-10 text-cyan-400/50" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M14 10l-2 1m0 0l-2-1m2 1v2.5M20 7l-2 1m2-1l-2-1m2 1v2.5M14 4l-2-1-2 1M4 7l2-1M4 7l2 1M4 7v2.5M12 21l-2-1m2 1l2-1m-2 1v-2.5M6 18l-2-1v-2.5M18 18l2-1v-2.5" />
                </svg>
              </div>
              <div>
                <h2 className="text-xl font-semibold text-white/80">时序知识图谱</h2>
                <p className="text-sm text-zinc-500 mt-1">上传视频开始构建多模态图谱</p>
              </div>
              <button
                onClick={() => setLeftDrawerOpen(true)}
                className="pointer-events-auto btn-accent px-6 py-2 rounded-lg text-sm font-medium"
              >
                开始上传
              </button>
            </div>
          </div>
        )}

        {/* Loading state overlay */}
        {isFetchingGraph && (
          <div className="absolute inset-0 flex items-center justify-center bg-black/20 pointer-events-none">
            <div className="flex items-center gap-3 glass-panel px-6 py-4 rounded-xl">
              <div className="w-5 h-5 border-2 border-cyan-400 border-t-transparent rounded-full animate-spin" />
              <span className="text-sm text-cyan-400">加载图谱...</span>
            </div>
          </div>
        )}

        {/* Graph stats overlay */}
        {graph && (
          <div className="absolute top-4 right-4 z-20">
            <div className="glass-panel rounded-lg px-3 py-2 space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-zinc-500">统计</div>
              <div className="flex items-center gap-3 text-xs">
                <span className="text-cyan-400 font-mono">{filteredGraph?.nodes.length ?? 0}</span>
                <span className="text-zinc-600">/</span>
                <span className="text-zinc-500 font-mono">{graph.nodes.length}</span>
                <span className="text-zinc-600">nodes</span>
              </div>
            </div>
          </div>
        )}

        {/* Mini legend */}
        {graph && (
          <div className="absolute bottom-4 left-4 z-20">
            <div className="glass-panel rounded-lg px-3 py-2">
              <div className="flex items-center gap-3 text-[10px]">
                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 rounded-full bg-cyan-400" />
                  <span className="text-zinc-500">事件</span>
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 rounded-full bg-violet-400" />
                  <span className="text-zinc-500">实体</span>
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 rounded-full bg-amber-400" />
                  <span className="text-zinc-500">片段</span>
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2 h-2 rounded-full bg-emerald-400" />
                  <span className="text-zinc-500">地点</span>
                </span>
              </div>
            </div>
          </div>
        )}

        {/* Left Drawer - Input & Control */}
        <LeftDrawer
          isOpen={leftDrawerOpen}
          onClose={() => setLeftDrawerOpen(false)}
          upload={upload}
          isUploading={isUploading}
          onUpload={handleUpload}
          job={job}
          isPolling={isPolling}
          onStartJob={startJob}
          onPurge={purgeGraph}
          isPurging={isPurging}
          isFetchingGraph={isFetchingGraph}
          isExpanding={isExpanding}
          onRefreshGraph={refreshGraph}
          jobProgress={jobProgress}
          error={error}
        />

        {/* Right Drawer - Semantic Output */}
        <RightDrawer
          isOpen={rightDrawerOpen}
          onClose={() => setRightDrawerOpen(false)}
          graph={graph}
          selectedNode={nodeDetail}
          onSelectNode={selectNode}
          entityMedia={entityMedia as Record<string, EntityMediaSnapshot>}
          equivalences={equivalences}
          semanticSummary={semanticSummary}
          apiBase={cfg.apiBase}
          tenantId={cfg.tenantId}
        />
      </main>

      {/* Bottom Timeline Bar */}
      <TimelineBar
        graph={graph}
        selectedNodeId={selectedNodeId}
        onSelectNode={selectNode}
        onSearch={search}
        isSearching={isSearching}
        searchResults={searchResults}
        quickAnswer={quickAnswer}
        isQuickRunning={isQuickRunning}
        onQuickQuestion={runQuickQuestion}
        visibleKinds={visibleKinds}
        onToggleKind={handleToggleKind}
      />
    </div>
  )
}

export default App
