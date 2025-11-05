import { useState, useEffect, useRef, useMemo } from 'react'
import { motion, AnimatePresence } from 'framer-motion'

interface LogEntry {
  id: string
  message: string
  timestamp: string
  type?: 'info' | 'success' | 'error' | 'warning'
}

interface VirtualLogViewerProps {
  logs: LogEntry[]
  itemHeight?: number
  containerHeight?: number
  maxItems?: number
}

export function VirtualLogViewer({
  logs,
  itemHeight = 32,
  containerHeight = 300,
  maxItems = 1000
}: VirtualLogViewerProps) {
  const [scrollTop, setScrollTop] = useState(0)
  const containerRef = useRef<HTMLDivElement>(null)

  const visibleCount = Math.ceil(containerHeight / itemHeight)
  const startIndex = Math.floor(scrollTop / itemHeight)
  const endIndex = Math.min(startIndex + visibleCount + 5, logs.length)

  const visibleLogs = useMemo(() => {
    return logs.slice(startIndex, endIndex)
  }, [logs, startIndex, endIndex])

  const totalHeight = Math.min(logs.length, maxItems) * itemHeight

  useEffect(() => {
    const container = containerRef.current
    if (!container) return

    const handleScroll = () => {
      setScrollTop(container.scrollTop)
    }

    container.addEventListener('scroll', handleScroll, { passive: true })
    return () => container.removeEventListener('scroll', handleScroll)
  }, [])

  useEffect(() => {
    if (containerRef.current) {
      containerRef.current.scrollTop = containerRef.current.scrollHeight
    }
  }, [logs.length])

  return (
    <div
      ref={containerRef}
      className='overflow-y-auto border border-slate-200 rounded-lg bg-white'
      style={{ height: containerHeight }}
    >
      <div style={{ height: totalHeight, position: 'relative' }}>
        <AnimatePresence>
          {visibleLogs.map((log, index) => (
            <motion.div
              key={log.id}
              initial={{ opacity: 0, x: -10 }}
              animate={{ opacity: 1, x: 0 }}
              exit={{ opacity: 0, x: 10 }}
              transition={{ duration: 0.2 }}
              style={{
                position: 'absolute',
                top: (startIndex + index) * itemHeight,
                height: itemHeight,
                width: '100%'
              }}
              className='flex items-center gap-3 px-4 border-b border-slate-50 hover:bg-slate-50 transition-colors'
            >
              <span className='text-xs text-slate-400 font-mono shrink-0 w-16 text-right'>
                {log.timestamp}
              </span>
              <span
                className={`text-sm flex-1 truncate ${
                  log.type === 'error'
                    ? 'text-red-600 font-medium'
                    : log.type === 'success'
                    ? 'text-green-600 font-medium'
                    : log.type === 'warning'
                    ? 'text-yellow-600'
                    : 'text-slate-700'
                }`}
              >
                {log.message}
              </span>
              {log.type && (
                <span
                  className={`shrink-0 w-2 h-2 rounded-full ${
                    log.type === 'error'
                      ? 'bg-red-500'
                      : log.type === 'success'
                      ? 'bg-green-500'
                      : log.type === 'warning'
                      ? 'bg-yellow-500'
                      : 'bg-blue-500'
                  }`}
                />
              )}
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </div>
  )
}
