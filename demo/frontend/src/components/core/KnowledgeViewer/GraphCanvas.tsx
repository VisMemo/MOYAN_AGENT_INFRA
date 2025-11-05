import { useEffect, useRef, useState, useMemo } from 'react'
import { motion } from 'framer-motion'

interface NodeData {
  id: string
  label: string
  type: string
  degree?: number
  importance?: number
}

interface EdgeData {
  source: string
  target: string
  label?: string
}

interface GraphData {
  nodes: NodeData[]
  edges: EdgeData[]
}

interface GraphCanvasProps {
  data: GraphData | null
  layout: 'hierarchical' | 'force'
  interactive: boolean
  onNodeSelect: (node: NodeData) => void
  className?: string
}

export function GraphCanvas({
  data,
  layout,
  interactive,
  onNodeSelect,
  className = ''
}: GraphCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const [zoomLevel, setZoomLevel] = useState(1)

  const filteredData = useMemo(() => {
    if (!data) return null

    const filteredNodes = data.nodes.filter((node) => {
      if (zoomLevel < 0.5) {
        return (node.importance || node.degree || 0) > 5
      } else if (zoomLevel < 1) {
        return (node.importance || node.degree || 0) > 2
      }
      return true
    })

    const nodeIds = new Set(filteredNodes.map((n) => n.id))
    const filteredEdges = data.edges.filter((edge) =>
      nodeIds.has(edge.source) && nodeIds.has(edge.target)
    )

    return { nodes: filteredNodes, edges: filteredEdges }
  }, [data, zoomLevel])

  const getNodePosition = (node: NodeData, index: number) => {
    if (!filteredData) return { x: 0, y: 0 }

    const nodeCount = filteredData.nodes.length
    const containerWidth = containerRef.current?.clientWidth || 800
    const containerHeight = containerRef.current?.clientHeight || 600

    const centerX = containerWidth / 2
    const centerY = containerHeight / 2
    const radius = Math.min(centerX, centerY) * 0.7

    const angle = (index / Math.max(nodeCount, 1)) * 2 * Math.PI
    const distance = radius * 0.5

    return {
      x: centerX + Math.cos(angle) * distance,
      y: centerY + Math.sin(angle) * distance
    }
  }

  const handleNodeClick = (node: NodeData) => {
    if (interactive) {
      onNodeSelect(node)
    }
  }

  return (
    <div
      ref={containerRef}
      className={`w-full h-full bg-white relative overflow-hidden ${className}`}
    >
      <svg
        width='100%'
        height='100%'
        viewBox='0 0 800 600'
        className='bg-slate-50'
      >
        <defs>
          <filter id='shadow'>
            <feDropShadow dx='0' dy='2' stdDeviation='3' floodOpacity='0.3' />
          </filter>
        </defs>

        {filteredData?.edges.map((edge, index) => {
          const sourceNode = filteredData.nodes.find((n) => n.id === edge.source)
          const targetNode = filteredData.nodes.find((n) => n.id === edge.target)

          if (!sourceNode || !targetNode) return null

          const sourceIndex = filteredData.nodes.indexOf(sourceNode)
          const targetIndex = filteredData.nodes.indexOf(targetNode)

          const sourcePos = getNodePosition(sourceNode, sourceIndex)
          const targetPos = getNodePosition(targetNode, targetIndex)

          return (
            <motion.line
              key={`edge-${index}`}
              initial={{ opacity: 0 }}
              animate={{ opacity: 0.3 }}
              x1={sourcePos.x}
              y1={sourcePos.y}
              x2={targetPos.x}
              y2={targetPos.y}
              stroke='#94a3b8'
              strokeWidth={1}
              className='transition-opacity'
            />
          )
        })}

        {filteredData?.nodes.map((node, index) => {
          const pos = getNodePosition(node, index)
          const size = Math.max(8, Math.min(20, (node.importance || node.degree || 1) * 2))

          return (
            <motion.g
              key={node.id}
              initial={{ opacity: 0, scale: 0 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: index * 0.01 }}
              className='cursor-pointer'
              onClick={() => handleNodeClick(node)}
            >
              <circle
                cx={pos.x}
                cy={pos.y}
                r={size}
                fill={node.type === 'entity' ? '#3b82f6' : node.type === 'concept' ? '#8b5cf6' : '#10b981'}
                filter='url(#shadow)'
                className='hover:opacity-80 transition-opacity'
              />
              {size > 12 && (
                <text
                  x={pos.x}
                  y={pos.y + size + 12}
                  textAnchor='middle'
                  className='text-xs fill-slate-600 font-medium'
                  fontSize={10}
                >
                  {node.label.length > 10 ? node.label.substring(0, 10) + '...' : node.label}
                </text>
              )}
            </motion.g>
          )
        })}
      </svg>

      {!data && (
        <div className='absolute inset-0 flex items-center justify-center bg-slate-50'>
          <div className='text-center'>
            <div className='w-8 h-8 border-4 border-blue-200 border-t-blue-600 rounded-full animate-spin mx-auto mb-2' />
            <p className='text-sm text-slate-500'>等待图谱数据加载...</p>
          </div>
        </div>
      )}
    </div>
  )
}
