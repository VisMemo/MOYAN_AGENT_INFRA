import { motion } from 'framer-motion'

interface LoadingStateProps {
  message?: string
  size?: 'sm' | 'md' | 'lg'
  className?: string
}

export function LoadingState({ message = '加载中...', size = 'md', className = '' }: LoadingStateProps) {
  const sizeConfig = {
    sm: { spinner: 'w-4 h-4', text: 'text-xs' },
    md: { spinner: 'w-8 h-8', text: 'text-sm' },
    lg: { spinner: 'w-12 h-12', text: 'text-base' }
  }

  const config = sizeConfig[size]

  return (
    <div className={`flex flex-col items-center justify-center p-8 ${className}`}>
      <motion.div
        animate={{ rotate: 360 }}
        transition={{ duration: 1, repeat: Infinity, ease: 'linear' }}
        className={`${config.spinner} border-4 border-blue-200 border-t-blue-600 rounded-full`}
      />
      <p className={`mt-3 text-slate-600 ${config.text}`}>{message}</p>
    </div>
  )
}

interface SkeletonProps {
  className?: string
  lines?: number
}

export function Skeleton({ className = '', lines = 1 }: SkeletonProps) {
  return (
    <div className={`animate-pulse ${className}`}>
      {Array.from({ length: lines }).map((_, i) => (
        <div
          key={i}
          className={`h-4 bg-slate-200 rounded mb-2 last:mb-0 ${lines > 1 ? 'w-3/4' : 'w-full'}`}
        />
      ))}
    </div>
  )
}
