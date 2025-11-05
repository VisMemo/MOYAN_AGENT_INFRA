import { GlobalHeader, ResponsiveLayout, Panel } from './components/Layout/ResponsiveLayout'
import { StreamlinedVideoUploader } from './components/VideoUploader/StreamlinedVideoUploader'
import { EnhancedProcessingStatus } from './components/ProcessingStatus/EnhancedProcessingStatus'
import { PerformanceEvaluator } from './components/PerformancePanel/PerformanceEvaluator'
import { AgentChat } from './components/AgentChat/AgentChat'
import { KnowledgeViewer } from './components/core/KnowledgeViewer'
import { SemanticTimeline } from './components/SemanticTimeline/SemanticTimeline'
import { useGraphStore } from './stores/graphStore'
import { useState } from 'react'

function App() {
  const { graphData } = useGraphStore()
  const [selectedNode, setSelectedNode] = useState<any>(null)

  return (
    <ResponsiveLayout>
      <GlobalHeader />

      <main className='max-w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 w-full'>
        <div className='grid grid-cols-12 gap-8'>
          {/* 左侧控制面板 - 25% */}
          <div className='col-span-12 lg:col-span-3 flex flex-col space-y-8'>
            <Panel title='视频上传' priority='high'>
              <StreamlinedVideoUploader />
            </Panel>

            <Panel title='处理状态' priority='high' collapsible defaultCollapsed={false}>
              <EnhancedProcessingStatus />
            </Panel>
          </div>

          {/* 中间主要内容区 - 50% */}
          <div className='col-span-12 lg:col-span-6 flex flex-col space-y-8'>
            {/* 知识图谱 */}
            <Panel title='知识图谱' priority='high'>
              <div className='min-h-[450px]'>
                <KnowledgeViewer
                  mode='full'
                  interactive={true}
                  graphData={graphData}
                  selectedNode={selectedNode}
                  onNodeSelect={setSelectedNode}
                />
              </div>
            </Panel>

            {/* Agent对话 */}
            <Panel title='Agent 对话' priority='high'>
              <div className='h-[520px]'>
                <AgentChat />
              </div>
            </Panel>
          </div>

          {/* 右侧上下文面板 - 25% */}
          <div className='col-span-12 lg:col-span-3 flex flex-col space-y-8'>
            <Panel title='语义时序' priority='medium' collapsible defaultCollapsed={false}>
              <SemanticTimeline />
            </Panel>

            <Panel title='性能评估' priority='low' collapsible defaultCollapsed={false}>
              <PerformanceEvaluator />
            </Panel>
          </div>
        </div>
      </main>
    </ResponsiveLayout>
  )
}

export default App
