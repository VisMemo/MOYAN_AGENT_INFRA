import { useState, useRef } from 'react'
import { motion } from 'framer-motion'
import { Upload, Link, Loader2 } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'

export function VideoUploader() {
  const [isUploading, setIsUploading] = useState(false)
  const [videoUrl, setVideoUrl] = useState('')
  const fileInputRef = useRef<HTMLInputElement>(null)
  const { currentJob, actions, jobActive } = useAppStore()

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()

    if (!videoUrl && !fileInputRef.current?.files?.[0]) {
      actions.addLog('请选择视频或填写 URL', 'warning')
      return
    }

    setIsUploading(true)
    try {
      const file = fileInputRef.current?.files?.[0]
      if (file) {
        await actions.startVideoProcessing(undefined, file)
      } else {
        await actions.startVideoProcessing(videoUrl)
      }
    } catch (error) {
      console.error('Upload failed:', error)
    } finally {
      setIsUploading(false)
    }
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-6"
    >
      <h2 className="text-lg font-semibold text-slate-900 mb-4">
        1. 视频上传
      </h2>

      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="flex flex-col sm:flex-row gap-3">
          <div className="flex-1">
            <div className="relative">
              <input
                type="text"
                value={videoUrl}
                onChange={(e) => setVideoUrl(e.target.value)}
                placeholder="输入视频 URL..."
                className="w-full px-4 py-2 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent outline-none transition"
                disabled={isUploading || !!currentJob}
              />
              <Link className="absolute right-3 top-2.5 h-5 w-5 text-slate-400" />
            </div>
          </div>

          <div className="flex gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept="video/*"
              className="hidden"
              disabled={isUploading || !!currentJob}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploading || jobActive}
              className="px-4 py-2 bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg font-medium transition disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
            >
              <Upload className="h-5 w-5" />
              选择文件
            </button>

            <button
              type="submit"
              disabled={isUploading || jobActive}
              className="px-6 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-medium transition disabled:opacity-50 disabled:cursor-not-allowed flex items-center gap-2"
            >
              {isUploading ? (
                <>
                  <Loader2 className="h-5 w-5 animate-spin" />
                  处理中...
                </>
              ) : (
                '开始处理'
              )}
            </button>
          </div>
        </div>

        {currentJob && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            className="mt-3 p-3 bg-blue-50 border border-blue-200 rounded-lg"
          >
            <p className="text-sm text-blue-700">
              任务 ID: <span className="font-mono font-medium">{currentJob}</span>
            </p>
          </motion.div>
        )}
      </form>
    </motion.div>
  )
}
