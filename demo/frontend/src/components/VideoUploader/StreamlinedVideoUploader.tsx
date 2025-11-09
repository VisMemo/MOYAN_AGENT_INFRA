import { useState, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { Upload, Link, X, CheckCircle, AlertCircle, FileVideo, HardDrive, Play, Loader2 } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'

export function StreamlinedVideoUploader() {
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [videoUrl, setVideoUrl] = useState('')
  const [uploadStatus, setUploadStatus] = useState<'idle' | 'ready' | 'uploading' | 'success' | 'error'>('idle')
  const [errorMessage, setErrorMessage] = useState('')

  const fileInputRef = useRef<HTMLInputElement>(null)
  const { currentJob, actions, jobActive } = useAppStore()

  const formatFileSize = (bytes: number) => {
    if (bytes === 0) return '0 Bytes'
    const k = 1024
    const sizes = ['Bytes', 'KB', 'MB', 'GB']
    const i = Math.floor(Math.log(bytes) / Math.log(k))
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i]
  }

  const handleFileSelect = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) {
      setSelectedFile(file)
      setUploadStatus('ready')

      // 创建预览URL
      const url = URL.createObjectURL(file)
      setPreviewUrl(url)

      // 清空URL输入
      setVideoUrl('')
      setErrorMessage('')
    }
  }

  const handleRemoveFile = () => {
    setSelectedFile(null)
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl)
      setPreviewUrl(null)
    }
    setUploadStatus('idle')
    setErrorMessage('')
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  const handleStartProcessing = async () => {
    if (!selectedFile && !videoUrl) {
      setErrorMessage('请选择视频文件或输入URL')
      return
    }

    setUploadStatus('uploading')
    setErrorMessage('')

    try {
      if (selectedFile) {
        await actions.startVideoProcessing(undefined, selectedFile)
      } else {
        await actions.startVideoProcessing(videoUrl)
      }
      setUploadStatus('success')
    } catch (error: any) {
      console.error('Processing failed:', error)
      setUploadStatus('error')
      setErrorMessage(error.message || '处理失败，请重试')
    }
  }

  const handleNewJob = () => {
    actions.reset()
    handleRemoveFile()
    setVideoUrl('')
    setUploadStatus('idle')
    setErrorMessage('')
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="bg-white rounded-xl shadow-lg p-4"
    >
      <h2 className="text-base font-semibold text-slate-900 mb-4">
        视频上传与处理
      </h2>

      {/* 视频预览区域 */}
      <AnimatePresence>
        {previewUrl ? (
          <motion.div
            initial={{ opacity: 0, scale: 0.9 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.9 }}
            className="relative bg-slate-900 rounded-lg overflow-hidden mb-4"
          >
            <video
              src={previewUrl}
              controls
              className="w-full h-48 object-contain"
              preload="metadata"
            >
              您的浏览器不支持视频播放
            </video>
            <button
              type="button"
              onClick={handleRemoveFile}
              className="absolute top-2 right-2 p-1.5 bg-black/50 hover:bg-black/70 text-white rounded-full transition"
              disabled={uploadStatus === 'uploading'}
            >
              <X className="h-4 w-4" />
            </button>

            {selectedFile && (
              <div className="absolute bottom-0 left-0 right-0 bg-black/70 text-white p-3">
                <div className="flex items-center gap-3 text-sm">
                  <div className="flex items-center gap-1.5">
                    <FileVideo className="h-4 w-4" />
                    <span>{selectedFile.name}</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <HardDrive className="h-4 w-4" />
                    <span>{formatFileSize(selectedFile.size)}</span>
                  </div>
                </div>
              </div>
            )}
          </motion.div>
        ) : (
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            className="border-2 border-dashed border-slate-300 rounded-lg p-6 text-center cursor-pointer hover:border-blue-400 hover:bg-blue-50/30 transition group mb-4"
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload className="h-8 w-8 text-slate-400 group-hover:text-blue-500 mx-auto mb-2" />
            <p className="text-sm text-slate-600">点击选择视频文件</p>
            <p className="text-xs text-slate-400 mt-1">支持 MP4, MOV, AVI 等格式</p>
          </motion.div>
        )}
      </AnimatePresence>

      <input
        ref={fileInputRef}
        type="file"
        accept="video/*"
        onChange={handleFileSelect}
        className="hidden"
        disabled={uploadStatus === 'uploading'}
      />

      {/* 或者使用URL */}
      {!previewUrl && (
        <div className="relative mb-4">
          <input
            type="text"
            value={videoUrl}
            onChange={(e) => setVideoUrl(e.target.value)}
            placeholder="或输入视频URL..."
            className="w-full px-4 py-2 pr-10 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent outline-none transition"
            disabled={uploadStatus === 'uploading' || !!currentJob}
          />
          <Link className="absolute right-3 top-2.5 h-5 w-5 text-slate-400" />
        </div>
      )}

      {/* 错误信息 */}
      <AnimatePresence>
        {errorMessage && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            className="bg-red-50 border border-red-200 rounded-lg p-3 flex items-start gap-2 text-red-700 mb-4"
          >
            <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" />
            <div>
              <p className="text-sm font-medium">处理失败</p>
              <p className="text-xs mt-1">{errorMessage}</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <div className="flex gap-3">
        <motion.button
          onClick={handleStartProcessing}
          disabled={uploadStatus === 'uploading' || (!selectedFile && !videoUrl) || jobActive}
          className="flex-1 px-6 py-3 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-medium transition disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
          whileHover={{ scale: currentJob ? 1 : 1.02 }}
          whileTap={{ scale: currentJob ? 1 : 0.98 }}
        >
          {uploadStatus === 'uploading' ? (
            <>
              <Loader2 className="h-5 w-5 animate-spin" />
              处理中...
            </>
          ) : uploadStatus === 'success' ? (
            <>
              <CheckCircle className="h-5 w-5" />
              处理完成
            </>
          ) : jobActive ? (
            <>
              <CheckCircle className="h-5 w-5" />
              任务进行中 (ID: {currentJob?.slice(0, 8)}…)
            </>
          ) : (
            <>
              <Play className="h-5 w-5" />
              开始执行 Pipeline
            </>
          )}
        </motion.button>
        <button
          type="button"
          onClick={handleNewJob}
          disabled={uploadStatus === 'uploading'}
          className="px-4 py-3 border border-slate-300 rounded-lg text-sm font-medium text-slate-600 hover:text-blue-600 hover:border-blue-400 transition disabled:opacity-50 disabled:cursor-not-allowed"
        >
          新建任务
        </button>
      </div>

      {/* 当前任务提示 */}
      {currentJob && uploadStatus !== 'success' && (
        <motion.div
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          className="mt-3 p-2 bg-blue-50 border border-blue-200 rounded-lg"
        >
          <div className="flex items-center gap-2">
            <div className="w-2 h-2 bg-blue-500 rounded-full animate-pulse" />
            <p className="text-xs text-blue-700">
              任务已启动，查看下方 Pipeline 流程获取详细信息
            </p>
          </div>
        </motion.div>
      )}
    </motion.div>
  )
}
