import { create } from 'zustand'

interface LogEntry {
  id: string
  message: string
  timestamp: string
  type?: 'info' | 'success' | 'error' | 'warning'
}

interface Notification {
  id: string
  type: 'info' | 'success' | 'error' | 'warning'
  message: string
  timestamp: number
}

interface UIState {
  logs: LogEntry[]
  notifications: Notification[]
  sidebarOpen: boolean
  activePanel: string

  actions: {
    addLog: (message: string, type?: LogEntry['type']) => void
    clearLogs: () => void
    addNotification: (notification: Omit<Notification, 'id' | 'timestamp'>) => void
    removeNotification: (id: string) => void
    toggleSidebar: () => void
    setActivePanel: (panel: string) => void
  }
}

export const useUIStore = create<UIState>((set) => ({
  logs: [],
  notifications: [],
  sidebarOpen: false,
  activePanel: 'video',

  actions: {
    addLog(message, type) {
      set((state) => ({
        logs: [
          ...state.logs,
          {
            id: Date.now().toString(),
            message,
            timestamp: new Date().toLocaleTimeString(),
            type: type || 'info',
          },
        ],
      }))
    },

    clearLogs() {
      set({ logs: [] })
    },

    addNotification(notification) {
      set((state) => ({
        notifications: [
          ...state.notifications,
          {
            ...notification,
            id: Date.now().toString(),
            timestamp: Date.now(),
          },
        ],
      }))
    },

    removeNotification(id) {
      set((state) => ({
        notifications: state.notifications.filter((n) => n.id !== id),
      }))
    },

    toggleSidebar() {
      set((state) => ({ sidebarOpen: !state.sidebarOpen }))
    },

    setActivePanel(panel) {
      set({ activePanel: panel })
    },
  },
}))
