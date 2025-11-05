import { useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { useUIStore } from '@/stores/uiStore'
import { X, CheckCircle, AlertCircle, AlertTriangle, Info } from 'lucide-react'

export function NotificationCenter() {
  const { notifications, actions } = useUIStore()

  useEffect(() => {
    const timers = notifications.map((notification) =>
      setTimeout(() => {
        actions.removeNotification(notification.id)
      }, 5000)
    )

    return () => {
      timers.forEach((timer) => clearTimeout(timer))
    }
  }, [notifications, actions])

  const getIcon = (type: string) => {
    switch (type) {
      case 'success':
        return <CheckCircle className='w-5 h-5 text-green-600' />
      case 'error':
        return <AlertCircle className='w-5 h-5 text-red-600' />
      case 'warning':
        return <AlertTriangle className='w-5 h-5 text-yellow-600' />
      default:
        return <Info className='w-5 h-5 text-blue-600' />
    }
  }

  const getBgColor = (type: string) => {
    switch (type) {
      case 'success':
        return 'bg-green-50 border-green-200'
      case 'error':
        return 'bg-red-50 border-red-200'
      case 'warning':
        return 'bg-yellow-50 border-yellow-200'
      default:
        return 'bg-blue-50 border-blue-200'
    }
  }

  return (
    <div className='fixed top-20 right-4 z-50 space-y-2'>
      <AnimatePresence>
        {notifications.map((notification) => (
          <motion.div
            key={notification.id}
            initial={{ opacity: 0, x: 300, scale: 0.8 }}
            animate={{ opacity: 1, x: 0, scale: 1 }}
            exit={{ opacity: 0, x: 300, scale: 0.8 }}
            transition={{ duration: 0.3 }}
            className={`${getBgColor(notification.type)} border rounded-lg shadow-lg p-4 max-w-sm`}
          >
            <div className='flex items-start gap-3'>
              {getIcon(notification.type)}
              <div className='flex-1'>
                <p className='text-sm font-medium text-slate-900'>{notification.message}</p>
              </div>
              <button
                onClick={() => actions.removeNotification(notification.id)}
                className='text-slate-400 hover:text-slate-600 transition-colors'
              >
                <X className='w-4 h-4' />
              </button>
            </div>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}
