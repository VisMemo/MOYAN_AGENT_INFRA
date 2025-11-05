import { GlobalHeader, ResponsiveLayout, Panel } from './components/Layout/ResponsiveLayout'
import { StreamlinedVideoUploader } from './components/VideoUploader/StreamlinedVideoUploader'
import { EnhancedProcessingStatus } from './components/ProcessingStatus/EnhancedProcessingStatus'
import { CompactMemoryMetrics } from './components/PerformancePanel/CompactMemoryMetrics'
import { AgentChat } from './components/AgentChat/AgentChat'
import { KnowledgeViewer } from './components/core/KnowledgeViewer'
import { useAppStore } from './stores/appStore'
import { useState } from 'react'

function App() {
  const { graphData } = useAppStore()
  const [selectedNode, setSelectedNode] = useState<any>(null)

  return (
    <ResponsiveLayout>
      <GlobalHeader />

      <main className='max-w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 w-full'>
        <div className='grid grid-cols-12 gap-6 h-[calc(100vh-80px-48px)]'>
          {/* 左侧控制面板 - 25% */}
          <div className='col-span-12 lg:col-span-3 space-y-6 overflow-y-auto'>
            <Panel title='视频上传' priority='high'>
              <StreamlinedVideoUploader />
            </Panel>

            <Panel title='处理状态' priority='high' collapsible defaultCollapsed={false}>
              <EnhancedProcessingStatus />
            </Panel>

            <Panel title='性能监控' priority='low' collapsible defaultCollapsed={true}>
              <CompactMemoryMetrics />
            </Panel>
          </div>

          {/* 中间主要内容区 - 50% */}
          <div className='col-span-12 lg:col-span-6 overflow-hidden'>
            <Panel title='知识图谱' priority='high' className='h-full'>
              <KnowledgeViewer
                mode='full'
                interactive={true}
                graphData={graphData}
                selectedNode={selectedNode}
                onNodeSelect={setSelectedNode}
              />
            </Panel>
          </div>

          {/* 右侧上下文面板 - 25% */}
          <div className='col-span-12 lg:col-span-3 space-y-6 overflow-y-auto'>
            <Panel title='Agent 对话' priority='high' className='h-[300px]'>
              <AgentChat />
            </Panel>

            <Panel title='系统状态' priority='medium' collapsible defaultCollapsed={true}>
              <div className='space-y-3 text-sm'>
                <div className='flex justify-between items-center p-2 bg-slate-50 rounded'>
                  <span className='text-slate-600'>CPU 使用</span>
                  <span className='font-medium text-slate-900'>25%</span>
                </div>
                <div className='flex justify-between items-center p-2 bg-slate-50 rounded'>
                  <span className='text-slate-600'>内存</span>
                  <span className='font-medium text-slate-900'>512MB</span>
                </div>
                <div className='flex justify-between items-center p-2 bg-slate-50 rounded'>
                  <span className='text-slate-600'>网络</span>
                  <span className='font-medium text-green-600'>正常</span>
                </div>
              </div>
            </Panel>
          </div>
        </div>
      </main>
    </ResponsiveLayout>
  )
}

export default App
