import { useEffect, useRef, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { RefreshCw, Eye, BarChart3, Layout, Network, GitBranch, CircleDot, Info } from 'lucide-react'
import cytoscape, { Core } from 'cytoscape'
import dagre from 'cytoscape-dagre'
import d3force from 'cytoscape-d3-force'
import { useAppStore } from '@/stores/appStore'

// Register layouts for cytoscape
cytoscape.use(dagre)
cytoscape.use(d3force)

type LayoutType = 'hierarchical' | 'circular' | 'concentric' | 'force' | 'breadthfirst'

export function KnowledgeGraph() {
  const containerRef = useRef<HTMLDivElement>(null)
  const cyRef = useRef<Core | null>(null)
  const [selectedLayout, setSelectedLayout] = useState<LayoutType>('force')
  const [selectedNode, setSelectedNode] = useState<any>(null)
  const { graphData, graphMode, actions, currentJob } = useAppStore()

  useEffect(() => {
    if (!graphData || !containerRef.current) return

    if (graphMode === 'interactive') {
      renderInteractiveGraph()
    } else {
      renderStaticGraph()
    }

    return () => {
      // 清理Cytoscape实例
      if (cyRef.current) {
        cyRef.current.destroy()
        cyRef.current = null
      }
    }
  }, [graphData, graphMode, selectedLayout])

  const renderInteractiveGraph = () => {
    if (!containerRef.current || !graphData) return

    const container = containerRef.current
    const containerWidth = container.clientWidth || 0
    const containerHeight = container.clientHeight || 0

    // Check graph data structure
    if (!graphData.nodes || !graphData.edges) return
    if (graphData.nodes.length === 0) return

    // Clean up existing instance
    if (cyRef.current) {
      cyRef.current.destroy()
    }

    try {
      const elements: any[] = []

      // Create a set of valid node IDs for validation
      const validNodeIds = new Set(graphData.nodes.map((node) => String(node.id)))
      console.log('Valid node IDs:', validNodeIds)

      // Precompute degree map from edges to drive node size visually
      const degreeMap = new Map<string, number>()
      try {
        (graphData.edges || []).forEach((edge: any) => {
          const s = String(edge.source ?? edge.src)
          const t = String(edge.target ?? edge.dst)
          degreeMap.set(s, (degreeMap.get(s) || 0) + 1)
          degreeMap.set(t, (degreeMap.get(t) || 0) + 1)
        })
      } catch {}

      // Add nodes（文本标签 + 自适应字体/尺寸）
      const nodeCount = graphData.nodes.length
      graphData.nodes.forEach((node: any) => {
        const nodeId = String(node.id)
        const labelText = getNodeLabel(node)
        const degreeVal = (degreeMap.get(nodeId) ?? Number(node.degree ?? 0)) || 0
        const fontSize = computeFontSize(labelText, nodeCount)
        const nodeSize = getNodeSize(degreeVal, nodeCount)

        elements.push({
          data: {
            id: nodeId,
            label: labelText,
            type: node.type,
            originalLabel: node.label,
            degree: degreeVal,
            fontSize,
            nodeSize,
            fullData: node,
          },
        })
      })

      // Add edges (only if both source and target nodes exist)
      const validEdges: any[] = []
      const invalidEdges: any[] = []
      graphData.edges.forEach((edge, index) => {
        const sourceId = String(edge.source ?? edge.src)
        const targetId = String(edge.target ?? edge.dst)

        // Only add edge if both source and target nodes exist
        if (validNodeIds.has(sourceId) && validNodeIds.has(targetId)) {
          validEdges.push({
            data: {
              id: `edge-${index}`,
              source: sourceId,
              target: targetId,
              label: edge.label || edge.rel || '',
              weight: edge.weight || 1,
            },
          })
        } else {
          invalidEdges.push({ sourceId, targetId, edge, index })
        }
      })

      if (invalidEdges.length > 0) {
        console.warn(`Found ${invalidEdges.length} invalid edges:`, invalidEdges)
      }

      elements.push(...validEdges)

      // Initialize Cytoscape
      const cy = cytoscape({
        container: containerRef.current,
        elements,
        style: getCytoscapeStyle(graphData.nodes.length) as any,
        minZoom: 0.1,
        maxZoom: 5,
      })

      if (!cy) {
        console.error('Failed to create Cytoscape instance')
        return
      }

      cyRef.current = cy

      // Add event listeners
      cy.on('tap', 'node', (evt) => {
        const node = evt.target
        setSelectedNode({
          ...node.data('fullData'),
          label: node.data('label'),
          type: node.data('type'),
        })
      })

      // Add click outside to close details
      cy.on('tap', (evt) => {
        if (evt.target === cy) {
          setSelectedNode(null)
        }
      })

      // Run layout after a short delay to ensure renderer is ready
      setTimeout(() => {
        try {
          // Check if renderer is available
          if (!cy.renderer()) {
            console.warn('Renderer not ready, skipping layout')
            return
          }

          // Use shared layout config function
          const layoutConfig = getLayoutConfig(selectedLayout)

          const layoutInstance = cy.layout(layoutConfig)
          layoutInstance.run()
          console.log('Layout started:', layoutConfig.name)
        } catch (layoutError) {
          console.error('Layout error:', layoutError)
          // Fallback to grid
          try {
            cy.layout({
              name: 'grid',
              spacingFactor: 1.5,
              preventOverlap: true,
            }).run()
            console.log('Fallback to grid layout')
          } catch (fallbackError) {
            console.error('Fallback layout also failed:', fallbackError)
          }
        }
      }, 120)

      // Fit once after layout (initial). 不在后续 resize 中强制 fit，避免用户缩放被重置
      cy.on('layoutstop', () => {
        try { cy.fit(undefined, 40) } catch {}
      })

      // 仅在容器/窗口尺寸变化时调用 resize，不主动 fit，保留用户缩放
      const onResize = () => { try { cy.resize() } catch {} }
      window.addEventListener('resize', onResize)
      cy.on('destroy', () => window.removeEventListener('resize', onResize))

    } catch (error) {
      console.error('Failed to render graph:', error)
    }
  }

  const getNodeLabel = (node: any): string => {
    // 去除 emoji，仅保留纯文本标签；为空则回退类型名
    const raw = (node?.label ?? '').toString().trim()
    if (!raw) return (node?.type ?? '').toString()
    try {
      return raw.replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/gu, '') || raw
    } catch {
      return raw
    }
  }

  const computeFontSize = (label: string, nodeCount: number): number => {
    let base = 12
    if (nodeCount > 30) base = 10
    if (nodeCount > 80) base = 8
    if (nodeCount > 150) base = 7
    const len = (label || '').length
    if (len > 18) base -= 2
    else if (len > 12) base -= 1
    return Math.max(6, base)
  }

  const getLayoutConfig = (layoutType: LayoutType): any => {
    const configs = {
      hierarchical: {
        name: 'dagre',
        rankDir: 'TB',
        ranker: 'longest-path',
        nodeSep: 50,
        rankSep: 100,
        spacingFactor: 1.2,
      },
      circular: {
        name: 'circle',
        startAngle: 1 / 2 * Math.PI,
        clockwise: true,
        avoidOverlap: true,
        spacingFactor: 1.5,
      },
      concentric: {
        name: 'concentric',
        concentric: (node: any) => node.degree(),
        minNodeSpacing: 30,
        spacingFactor: 1.2,
        levelWidth: (nodes: any) => nodes.maxDegree() / 4 || 1,
      },
      force: {
        // 使用内置 COSE 布局替代第三方 d3-force，避免不兼容报错
        name: 'cose',
        animate: true,
        randomize: true,
        refresh: 20,
        fit: true,
        padding: 30,
        nodeRepulsion: 12000,
        idealEdgeLength: 80,
        edgeElasticity: 0.2,
        gravity: 1,
        numIter: 700,
        initialTemp: 200,
        coolingFactor: 0.95,
        minTemp: 1.0,
      },
      breadthfirst: {
        name: 'breadthfirst',
        directed: true,
        padding: 30,
        spacingFactor: 1.2,
        avoidOverlap: true,
      },
    }

    return configs[layoutType]
  }

  const getCytoscapeStyle = (nodeCount: number = 1) => {
    return [
      {
        selector: 'node',
        style: {
          'background-color': (ele: any) => getNodeColor(ele.data('type')),
          'label': 'data(label)',
          'text-wrap': 'wrap',
          'text-max-width': '80px',
          'text-valign': 'center',
          'text-halign': 'center',
          'font-size': 'data(fontSize)',
          'min-zoomed-font-size': 4,
          'font-weight': '500',
          'color': '#1e293b',
          'text-background-opacity': 0.95,
          'text-background-color': '#ffffff',
          'text-background-shape': 'roundrectangle',
          'text-background-padding': '1px',
          'border-width': (ele: any) => Math.min(ele.data('degree') / 4 + 1, 3),  // 从4px减小到3px
          'border-color': (ele: any) => getBorderColor(ele.data('type')),
          'border-opacity': 0.6,
          'width': 'data(nodeSize)',
          'height': 'data(nodeSize)',
          'overlay-padding': '3px',
          'z-index': 10,
        }
      },
      {
        selector: 'edge',
        style: {
          'width': (ele: any) => Math.min((ele.data('weight') || 1) * 1, 2),
          'line-color': '#cbd5e1',
          'target-arrow-color': '#cbd5e1',
          'target-arrow-shape': 'triangle',
          'curve-style': 'bezier',
          'label': 'data(label)',
          'font-size': '6px',  // 从7px进一步减小到6px
          'text-rotation': 'autorotate',
          'text-margin-y': -6,
          'text-background-opacity': 0.9,
          'text-background-color': '#ffffff',
          'text-background-shape': 'roundrectangle',
          'text-background-padding': '1px',
          'color': '#475569',
        }
      },
      {
        selector: 'node:selected',
        style: {
          'border-width': '4px',
          'border-color': '#3b82f6',
          'border-opacity': 1,
          'background-opacity': 0.95,
        }
      },
      {
        selector: 'edge:selected',
        style: {
          'line-color': '#3b82f6',
          'target-arrow-color': '#3b82f6',
          'width': 4,
        }
      },
    ]
  }

  const getBorderColor = (type: string): string => {
    const colors: Record<string, string> = {
      img: '#1d4ed8',
      semantic: '#059669',
      episodic: '#d97706',
      person: '#7c3aed',
      location: '#db2777',
      action: '#d97706',
      time: '#0891b2',
      object: '#0d9488',
      concept: '#9333ea',
    }
    return colors[type] || '#475569'
  }

  const getNodeSize = (degree: number, nodeCount: number = 1): number => {
    // 自适应调整：根据节点数量调整基础大小
    // 节点越多，基础尺寸越小
    let base = 12
    if (nodeCount > 20) base = 10
    if (nodeCount > 50) base = 8
    if (nodeCount > 100) base = 6

    const multiplier = 1 + Math.min(degree / 20, 1.1)  // 进一步减小度数影响
    const maxSize = Math.max(base * multiplier, 12)  // 确保最小可见
    return Math.min(maxSize, base * 2)  // 最大不超过基础大小的2倍
  }

  const handleLayoutChange = (layout: LayoutType) => {
    setSelectedLayout(layout)
    if (cyRef.current) {
      try {
        // Use different layouts based on selection
        let layoutConfig
        switch (layout) {
          case 'hierarchical':
            layoutConfig = {
              name: 'dagre',
              rankDir: 'TB',
              ranker: 'longest-path',
              nodeSep: 50,
              rankSep: 100,
              spacingFactor: 1.2,
            }
            break
          case 'circular':
            layoutConfig = {
              name: 'circle',
              startAngle: 1 / 2 * Math.PI,
              clockwise: true,
              avoidOverlap: true,
              spacingFactor: 1.5,
            }
            break
          case 'force':
            layoutConfig = getLayoutConfig('force')
            break
          default:
            layoutConfig = {
              name: 'dagre',
              rankDir: 'TB',
              ranker: 'longest-path',
              nodeSep: 50,
              rankSep: 100,
              spacingFactor: 1.2,
            }
        }
        const layoutInstance = cyRef.current.layout(layoutConfig)
        layoutInstance.run()
      } catch (layoutError) {
        console.error('Layout change error:', layoutError)
        // Fallback to grid
        try {
          cyRef.current.layout({
            name: 'grid',
            spacingFactor: 1.5,
            preventOverlap: true,
          }).run()
        } catch (fallbackError) {
          console.error('Fallback layout also failed:', fallbackError)
        }
      }
    }
  }

  const renderStaticGraph = () => {
    if (!containerRef.current || !graphData) return

    const { nodes, edges, stats, faces } = graphData

    // 统计节点类型
    const nodeTypes = nodes.reduce((acc: Record<string, number>, node) => {
      acc[node.type] = (acc[node.type] || 0) + 1
      return acc
    }, {})

    // 统计度数分布
    const degreeStats = nodes.reduce((acc: Record<string, number>, node) => {
      const degree = node.degree || 0
      const bucket = degree === 0 ? '0' : degree <= 5 ? '1-5' : degree <= 10 ? '6-10' : '10+'
      acc[bucket] = (acc[bucket] || 0) + 1
      return acc
    }, {})

    containerRef.current.innerHTML = `
      <div class="space-y-4">
        <div class="text-center">
          <h3 class="text-lg font-semibold text-slate-900 mb-4">知识图谱统计</h3>
          <div class="grid grid-cols-3 gap-4 max-w-md mx-auto">
            <div class="p-3 bg-blue-50 rounded-lg">
              <div class="text-2xl font-bold text-blue-600">${stats?.nodeCount ?? nodes.length}</div>
              <div class="text-sm text-slate-600">节点</div>
            </div>
            <div class="p-3 bg-green-50 rounded-lg">
              <div class="text-2xl font-bold text-green-600">${stats?.edgeCount ?? edges.length}</div>
              <div class="text-sm text-slate-600">边</div>
            </div>
            <div class="p-3 bg-purple-50 rounded-lg">
              <div class="text-2xl font-bold text-purple-600">${stats?.memoryCount ?? 0}</div>
              <div class="text-sm text-slate-600">记忆</div>
            </div>
          </div>
        </div>

        <div class="grid grid-cols-2 gap-4">
          <div class="bg-white border border-slate-200 rounded-lg p-4">
            <h4 class="font-medium text-slate-900 mb-3">节点类型分布</h4>
            <div class="space-y-2">
              ${Object.entries(nodeTypes).map(([type, count]) => `
                <div class="flex items-center justify-between">
                  <div class="flex items-center gap-2">
                    <div class="w-3 h-3 rounded-full" style="background-color: ${getNodeColor(type)}"></div>
                    <span class="text-sm text-slate-700">${type}</span>
                  </div>
                  <span class="text-sm font-medium text-slate-900">${count}</span>
                </div>
              `).join('')}
            </div>
          </div>

          <div class="bg-white border border-slate-200 rounded-lg p-4">
            <h4 class="font-medium text-slate-900 mb-3">连接度分布</h4>
            <div class="space-y-2">
              ${Object.entries(degreeStats).map(([bucket, count]) => `
                <div class="flex items-center justify-between">
                  <span class="text-sm text-slate-700">${bucket} 连接</span>
                  <span class="text-sm font-medium text-slate-900">${count}</span>
                </div>
              `).join('')}
            </div>
          </div>
        </div>

        <div class="bg-white border border-slate-200 rounded-lg p-4">
          <h4 class="font-medium text-slate-900 mb-3">可视化图例</h4>
          <div class="grid grid-cols-2 gap-4">
            <div>
              <div class="text-sm font-medium text-slate-700 mb-2">节点颜色</div>
              <div class="space-y-2">
                <div class="flex items-center gap-2">
                  <div class="w-4 h-4 rounded-full bg-blue-500"></div>
                  <span class="text-xs text-slate-600">图像节点 (img)</span>
                </div>
                <div class="flex items-center gap-2">
                  <div class="w-4 h-4 rounded-full bg-green-500"></div>
                  <span class="text-xs text-slate-600">语义节点 (semantic)</span>
                </div>
                <div class="flex items-center gap-2">
                  <div class="w-4 h-4 rounded-full bg-orange-500"></div>
                  <span class="text-xs text-slate-600">情节节点 (episodic)</span>
                </div>
              </div>
            </div>
            <div>
              <div class="text-sm font-medium text-slate-700 mb-2">节点大小</div>
              <div class="space-y-2">
                <div class="flex items-center gap-2">
                  <div class="w-3 h-3 rounded-full bg-slate-400"></div>
                  <span class="text-xs text-slate-600">普通节点</span>
                </div>
                <div class="flex items-center gap-2">
                  <div class="w-5 h-5 rounded-full bg-slate-500"></div>
                  <span class="text-xs text-slate-600">高连接度节点</span>
                </div>
                <div class="text-xs text-slate-500 mt-1">
                  💡 节点大小 = 基础大小 × (1 + 连接度 × 0.3)
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="bg-slate-50 rounded-lg p-6 min-h-96 flex items-center justify-center">
          <div class="text-center">
            <BarChart3 className="h-16 w-16 text-slate-400 mx-auto mb-4" />
            <p class="text-slate-600">图谱数据已加载 (${nodes.length} 节点, ${edges.length} 边)</p>
            <p class="text-sm text-slate-500 mt-2">使用交互模式查看图谱可视化</p>
            <p class="text-xs text-slate-400 mt-2">
              💡 提示：图像节点显示为蓝色，语义节点显示为绿色，情节节点显示为橙色
            </p>
          </div>
        </div>

        ${faces && faces.length > 0 ? `
          <div class="bg-white border border-slate-200 rounded-lg p-4">
            <div class="flex items-center gap-2 mb-3">
              <Users className="h-5 w-5 text-slate-600" />
              <h4 class="font-medium text-slate-900">关键人物</h4>
            </div>
            <div class="flex flex-wrap gap-2">
              ${faces.map((face: any) => `<span class="px-3 py-1 bg-slate-100 rounded-full text-sm text-slate-700">${face}</span>`).join('')}
            </div>
          </div>
        ` : ''}
      </div>
    `
  }

  const getNodeColor = (type: string, node?: any) => {
    // 增强颜色方案
    const colors: Record<string, string> = {
      img: '#3b82f6',         // 蓝色 - 图像
      semantic: '#10b981',    // 绿色 - 语义
      episodic: '#f59e0b',    // 橙色 - 情节
      person: '#8b5cf6',
      location: '#ec4899',
      action: '#f59e0b',
      time: '#06b6d4',
      object: '#14b8a6',
      concept: '#a855f7',
    }

    // 根据度数调整颜色亮度
    const baseColor = colors[type] || '#64748b'
    if (node && node.degree > 0) {
      // 高连接度节点使用更亮的颜色
      const brightness = Math.min(node.degree / 10, 1)
      return adjustColorBrightness(baseColor, brightness)
    }

    return baseColor
  }

  const adjustColorBrightness = (color: string, factor: number) => {
    // 调整颜色亮度的辅助函数
    const hex = color.replace('#', '')
    const r = Math.min(255, parseInt(hex.substring(0, 2), 16) + factor * 50)
    const g = Math.min(255, parseInt(hex.substring(2, 4), 16) + factor * 50)
    const b = Math.min(255, parseInt(hex.substring(4, 6), 16) + factor * 50)
    return `rgb(${r}, ${g}, ${b})`
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-4"
    >
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-base font-semibold text-slate-900">
          知识图谱
        </h2>
        <div className="flex gap-2">
          <div className="flex bg-slate-100 rounded-md p-0.5">
            <button
              onClick={() => actions.setGraphMode('interactive')}
              className={`px-2 py-1 rounded text-xs font-medium transition ${
                graphMode === 'interactive'
                  ? 'bg-white text-blue-600 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Eye className="h-3 w-3 inline mr-0.5" />
              交互
            </button>
            <button
              onClick={() => actions.setGraphMode('static')}
              className={`px-2 py-1 rounded text-xs font-medium transition ${
                graphMode === 'static'
                  ? 'bg-white text-blue-600 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <BarChart3 className="h-3 w-3 inline mr-0.5" />
              统计
            </button>
          </div>
          <button
            onClick={() => actions.loadGraphData()}
            disabled={!currentJob}
            className="p-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-md transition disabled:opacity-50"
            title="刷新"
          >
            <RefreshCw className="h-3 w-3" />
          </button>
          <button
            onClick={() => {
              try { cyRef.current?.fit(undefined, 40) } catch {}
            }}
            className="p-1.5 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-md transition ml-1"
            title="自适应视图"
          >
            <Eye className="h-3 w-3" />
          </button>
        </div>
      </div>

      {/* Layout Selection */}
      {graphData && graphMode === 'interactive' && (
        <div className="mb-3 bg-slate-50 rounded-lg p-3">
          <div className="flex items-center gap-2 mb-2">
            <Layout className="h-4 w-4 text-slate-600" />
            <h3 className="text-xs font-medium text-slate-900">布局算法</h3>
          </div>
          <div className="grid grid-cols-3 gap-1.5">
            {[
              { type: 'hierarchical', icon: GitBranch, name: '分层', key: 'hierarchical' },
              { type: 'circular', icon: CircleDot, name: '环形', key: 'circular' },
              { type: 'force', icon: Network, name: '力导', key: 'force' },
            ].map((option) => {
              const Icon = option.icon
              return (
                <button
                  key={option.key}
                  onClick={() => handleLayoutChange(option.type as LayoutType)}
                  className={`p-2 rounded-md border transition-all text-center ${
                    selectedLayout === option.type
                      ? 'border-blue-500 bg-blue-50'
                      : 'border-slate-200 bg-white hover:border-slate-300'
                  }`}
                  title={option.name}
                >
                  <Icon className="h-4 w-4 mb-1 text-slate-700 mx-auto" />
                  <div className="text-xs font-medium text-slate-900">{option.name}</div>
                </button>
              )
            })}
          </div>
        </div>
      )}

      <div className="space-y-3">
        <AnimatePresence mode="wait">
          <motion.div
            key={graphMode}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            className="h-80 border border-slate-200 rounded-lg overflow-hidden"
          >
            {graphMode === 'interactive' ? (
              <div className="relative">
                <div
                  ref={containerRef}
                  className="w-full bg-white"
                  style={{
                    cursor: 'grab',
                    height: '320px',
                    minHeight: '320px'
                  }}
                />

                {/* Compact Node Details Modal */}
                <AnimatePresence>
                  {selectedNode && (
                    <motion.div
                      initial={{ opacity: 0, scale: 0.9 }}
                      animate={{ opacity: 1, scale: 1 }}
                      exit={{ opacity: 0, scale: 0.9 }}
                      className="absolute top-2 right-2 bg-white border border-slate-200 rounded-lg shadow-xl p-3 max-w-xs z-50"
                    >
                      <div className="flex items-start justify-between mb-2">
                        <div className="flex items-center gap-1.5">
                          <Info className="h-4 w-4 text-blue-600" />
                          <h4 className="text-sm font-semibold text-slate-900">节点详情</h4>
                        </div>
                        <button
                          onClick={() => setSelectedNode(null)}
                          className="text-slate-400 hover:text-slate-600 text-xs"
                        >
                          ✕
                        </button>
                      </div>

                      <div className="space-y-2 text-xs">
                        <div>
                          <span className="text-slate-500">类型:</span>
                          <span className="ml-1 font-medium text-slate-900">{selectedNode.type}</span>
                        </div>
                        <div>
                          <span className="text-slate-500">标签:</span>
                          <span className="ml-1 text-slate-700">{selectedNode.label}</span>
                        </div>
                        {selectedNode.degree && (
                          <div>
                            <span className="text-slate-500">连接度:</span>
                            <span className="ml-1 text-slate-700">{selectedNode.degree}</span>
                          </div>
                        )}
                      </div>
                    </motion.div>
                  )}
                </AnimatePresence>
              </div>
            ) : (
              <div
                ref={containerRef}
                className="w-full h-full p-4 bg-slate-50 overflow-y-auto"
              />
            )}
          </motion.div>
        </AnimatePresence>

        {!graphData && (
          <div className="flex items-center justify-center h-full text-slate-500">
            <div className="text-center">
              <BarChart3 className="h-8 w-8 mx-auto mb-2 text-slate-300" />
              <p className="text-sm">等待图谱数据加载...</p>
            </div>
          </div>
        )}
      </div>
    </motion.div>
  )
}
