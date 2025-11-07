import { useState, useEffect } from 'react'
import { motion } from 'framer-motion'
import type { ReactNode } from 'react'

interface ResponsiveLayoutProps {
  children: ReactNode
  className?: string
}

export function ResponsiveLayout({ children, className = '' }: ResponsiveLayoutProps) {
  const [layoutMode, setLayoutMode] = useState<'desktop' | 'tablet' | 'mobile'>('desktop')

  useEffect(() => {
    const handleResize = () => {
      const width = window.innerWidth
      if (width >= 1280) {
        setLayoutMode('desktop')
      } else if (width >= 1024) {
        setLayoutMode('tablet')
      } else {
        setLayoutMode('mobile')
      }
    }

    handleResize()
    window.addEventListener('resize', handleResize)
    return () => window.removeEventListener('resize', handleResize)
  }, [])

  const getLayoutClass = () => {
    switch (layoutMode) {
      case 'mobile':
        return 'flex flex-col h-auto'
      case 'tablet':
        return 'grid grid-cols-2 gap-8 h-auto min-h-[calc(100vh-80px)]'
      case 'desktop':
      default:
        return 'grid grid-cols-12 gap-8 h-auto min-h-[calc(100vh-80px)]'
    }
  }

  return (
    <div className={`min-h-screen bg-gradient-to-br from-slate-50 to-slate-100 ${className}`}>
      {children}
    </div>
  )
}

interface PanelProps {
  children: ReactNode
  title?: string
  priority?: 'high' | 'medium' | 'low'
  collapsible?: boolean
  defaultCollapsed?: boolean
  className?: string
  colSpan?: {
    desktop?: number
    tablet?: number
  }
}

export function Panel({
  children,
  title,
  priority = 'medium',
  collapsible = false,
  defaultCollapsed = false,
  className = '',
  colSpan
}: PanelProps) {
  const [isCollapsed, setIsCollapsed] = useState(defaultCollapsed)

  const getPanelClass = () => {
    const baseClass = 'bg-white rounded-xl shadow-lg transition-all duration-200 overflow-hidden'
    const priorityClass = {
      high: 'ring-2 ring-blue-100 border-blue-200',
      medium: 'ring-1 ring-slate-100 border-slate-200',
      low: 'border border-slate-200'
    }[priority]

    return `${baseClass} ${priorityClass} ${className}`
  }

  const getGridSpan = () => {
    if (!colSpan) return ''

    const { desktop, tablet } = colSpan
    let spans = ''

    if (desktop) spans += `lg:col-span-${Math.min(desktop, 12)}`
    if (tablet) spans += spans ? ` md:col-span-${Math.min(tablet, 12)}` : `md:col-span-${Math.min(tablet, 12)}`

    return spans
  }

  return (
    <motion.div
      className={`${getPanelClass()} ${getGridSpan()}`}
      layout
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
    >
      {(title || collapsible) && (
        <div className='flex items-center justify-between p-5 border-b border-slate-100 bg-white'>
          {title && <h3 className='font-semibold text-slate-900'>{title}</h3>}
          {collapsible && (
            <button
              onClick={() => setIsCollapsed(!isCollapsed)}
              className='p-2 hover:bg-slate-100 rounded-lg transition text-slate-600'
            >
              {isCollapsed ? '▼' : '▲'}
            </button>
          )}
        </div>
      )}
      <div className={`${!isCollapsed ? 'p-5' : ''}`}>
        {!isCollapsed && (
          <div className="overflow-y-auto max-h-full">
            {children}
          </div>
        )}
      </div>
    </motion.div>
  )
}

import { useAppStore } from '@/stores/appStore'

export function GlobalHeader() {
  const { actions } = useAppStore()

  useEffect(() => {
    // 页面初次载入时，尝试从本地缓存恢复
    actions.restoreFromCache()
  }, [actions])

  return (
    <header className='bg-white shadow-sm border-b border-slate-200 h-[80px]'>
      <div className='max-w-full mx-auto px-6 lg:px-10 h-full'>
        <div className='flex items-center justify-between h-full'>
          <motion.h1
            initial={{ opacity: 0, x: -20 }}
            animate={{ opacity: 1, x: 0 }}
            className='text-2xl font-bold text-slate-900'
          >
            VisMemo
          </motion.h1>
          <div className='flex items-center gap-3'>
            <button
              onClick={() => actions.restoreFromCache()}
              className='px-3 py-1.5 text-xs border border-slate-200 rounded-lg text-slate-600 hover:text-slate-900 hover:border-slate-300 transition-colors bg-white shadow-sm'
            >
              读取缓存
            </button>
            <button
              onClick={() => actions.saveCache()}
              className='px-3 py-1.5 text-xs border border-slate-200 rounded-lg text-slate-600 hover:text-slate-900 hover:border-slate-300 transition-colors bg-white shadow-sm'
            >
              保存缓存
            </button>
            <motion.span
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.2 }}
              className='text-sm text-slate-500'
            >
              智能视频理解与记忆检索系统
            </motion.span>
          </div>
        </div>
      </div>
    </header>
  )
}
