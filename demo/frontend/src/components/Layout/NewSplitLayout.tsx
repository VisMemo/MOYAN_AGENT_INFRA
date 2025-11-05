import { motion } from 'framer-motion'
import type { ReactNode } from 'react'

interface NewSplitLayoutProps {
  leftPanel: ReactNode
  rightTopPanel: ReactNode
  rightBottomLeftPanel: ReactNode
  rightBottomRightPanel: ReactNode
}

export function NewSplitLayout({
  leftPanel,
  rightTopPanel,
  rightBottomLeftPanel,
  rightBottomRightPanel,
}: NewSplitLayoutProps) {
  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100">
      <header className="bg-white shadow-sm border-b border-slate-200">
        <div className="max-w-full mx-auto px-4 sm:px-6 lg:px-8 py-4">
          <div className="flex items-center justify-between">
            <motion.h1
              initial={{ opacity: 0, x: -20 }}
              animate={{ opacity: 1, x: 0 }}
              className="text-2xl font-bold text-slate-900"
            >
              VisMemo
            </motion.h1>
            <motion.span
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.2 }}
              className="text-sm text-slate-500"
            >
              智能视频理解与记忆检索系统
            </motion.span>
          </div>
        </div>
      </header>

      <main className="max-w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
        <div className="grid grid-cols-12 gap-6 h-[calc(100vh-120px)]">
          {/* 左侧面板 - 1/3 宽度 */}
          <motion.div
            initial={{ opacity: 0, x: -20 }}
            animate={{ opacity: 1, x: 0 }}
            className="col-span-12 lg:col-span-4 space-y-6 overflow-y-auto"
          >
            {leftPanel}
          </motion.div>

          {/* 右侧面板 - 2/3 宽度 */}
          <motion.div
            initial={{ opacity: 0, x: 20 }}
            animate={{ opacity: 1, x: 0 }}
            className="col-span-12 lg:col-span-8 grid grid-rows-2 gap-6 h-full overflow-hidden"
          >
            {/* 右上角 - 知识图谱大图 */}
            <div className="row-span-1 overflow-hidden">
              {rightTopPanel}
            </div>

            {/* 右下角 - 左右分栏 */}
            <div className="row-span-1 grid grid-cols-2 gap-6 overflow-hidden">
              <div className="overflow-hidden">
                {rightBottomLeftPanel}
              </div>
              <div className="overflow-hidden">
                {rightBottomRightPanel}
              </div>
            </div>
          </motion.div>
        </div>
      </main>
    </div>
  )
}
