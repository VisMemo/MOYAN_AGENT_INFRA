import { useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'

interface KnowledgeViewerProps {
  mode?: 'full' | 'compact'
  interactive?: boolean
  className?: string
  graphData?: any
  selectedNode?: any
  onNodeSelect?: (node: any) => void
}

export function KnowledgeViewer({
  mode = 'full',
  interactive = true,
  className = '',
  graphData,
  selectedNode,
  onNodeSelect
}: KnowledgeViewerProps) {
  const [viewMode, setViewMode] = useState<'graph' | 'stats'>('graph')

  return (
    <div className={`bg-white rounded-xl shadow-lg ${className} flex flex-col h-full`}>
      <div className='flex items-center justify-between p-5 border-b border-slate-100 flex-shrink-0'>
        <h3 className='font-semibold text-slate-900'>知识图谱</h3>
        <div className='flex items-center gap-2'>
          <div className='flex bg-slate-100 rounded-md p-0.5'>
            <button
              onClick={() => setViewMode('graph')}
              className={`px-3 py-1 rounded text-xs font-medium transition ${
                viewMode === 'graph'
                  ? 'bg-white text-blue-600 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              图谱
            </button>
            <button
              onClick={() => setViewMode('stats')}
              className={`px-3 py-1 rounded text-xs font-medium transition ${
                viewMode === 'stats'
                  ? 'bg-white text-blue-600 shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              统计
            </button>
          </div>
        </div>
      </div>

      <div className='relative flex-1 min-h-0'>
        <AnimatePresence mode='wait'>
          {viewMode === 'graph' ? (
            <motion.div
              key='graph'
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className='w-full h-full p-4'
            >
              {interactive && graphData && onNodeSelect && (
                <div className='absolute top-2 left-2 z-10 bg-white rounded-lg shadow-md p-2 text-xs text-slate-600'>
                  点击节点查看详情
                </div>
              )}

              <div className='w-full h-full bg-slate-50 rounded-lg flex items-center justify-center'>
                {graphData ? (
                  <div className='text-sm text-slate-600'>
                    图谱数据已加载（共 {graphData?.nodes?.length || 0} 个节点）
                  </div>
                ) : (
                  <div className='text-sm text-slate-500'>等待图谱数据加载...</div>
                )}
              </div>
            </motion.div>
          ) : (
            <motion.div
              key='stats'
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className='w-full h-full p-4 overflow-y-auto'
            >
              {graphData ? (
                <div className='space-y-2 text-sm'>
                  <div className='grid grid-cols-2 gap-4'>
                    <div className='bg-slate-50 p-3 rounded-lg'>
                      <div className='text-slate-600 text-xs'>节点总数</div>
                      <div className='text-xl font-bold text-slate-900'>{graphData?.nodes?.length || 0}</div>
                    </div>
                    <div className='bg-slate-50 p-3 rounded-lg'>
                      <div className='text-slate-600 text-xs'>关系总数</div>
                      <div className='text-xl font-bold text-slate-900'>{graphData?.edges?.length || 0}</div>
                    </div>
                  </div>
                  {selectedNode && (
                    <div className='bg-blue-50 p-3 rounded-lg mt-4'>
                      <div className='text-slate-600 text-xs mb-1'>选中节点</div>
                      <div className='font-medium text-slate-900'>{selectedNode.label || selectedNode.id}</div>
                      <div className='text-xs text-slate-500 mt-1'>{selectedNode.type}</div>
                    </div>
                  )}
                </div>
              ) : (
                <div className='text-sm text-slate-500 text-center py-8'>无图谱数据</div>
              )}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  )
}
