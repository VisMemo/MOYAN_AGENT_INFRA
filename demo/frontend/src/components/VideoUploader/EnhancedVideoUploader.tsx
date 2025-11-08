import { useState, useRef } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { Upload, Link, X, CheckCircle, AlertCircle, FileVideo, HardDrive } from 'lucide-react'
import { useAppStore } from '@/stores/appStore'

interface EnhancedVideoUploaderProps {
  compact?: boolean
}

export function EnhancedVideoUploader({ compact = false }: EnhancedVideoUploaderProps) {
  const [isUploading, setIsUploading] = useState(false)
  const [uploadProgress, setUploadProgress] = useState(0)
  const [videoUrl, setVideoUrl] = useState('')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [uploadStatus, setUploadStatus] = useState<'idle' | 'uploading' | 'success' | 'error'>('idle')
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

  const handleFileSelect = (file: File) => {
    // 创建预览
    const url = URL.createObjectURL(file)
    setPreviewUrl(url)
    setSelectedFile(file)
    setUploadStatus('idle')
    setErrorMessage('')

    // 获取视频信息
    const video = document.createElement('video')
    video.src = url
    video.onloadedmetadata = () => {
      console.log('Video duration:', video.duration)
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()

    if (!videoUrl && !selectedFile) {
      setErrorMessage('请选择视频或填写URL')
      return
    }

    setIsUploading(true)
    setUploadStatus('uploading')
    setErrorMessage('')

    try {
      const file = selectedFile
      if (file) {
        // 模拟上传进度
        const progressInterval = setInterval(() => {
          setUploadProgress(prev => {
            if (prev >= 90) {
              clearInterval(progressInterval)
              return 90
            }
            return prev + Math.random() * 10
          })
        }, 200)

        await actions.startVideoProcessing(undefined, file)

        clearInterval(progressInterval)
        setUploadProgress(100)
      } else {
        await actions.startVideoProcessing(videoUrl)
      }

      setUploadStatus('success')

      // 3秒后清理状态
      setTimeout(() => {
        setUploadStatus('idle')
        setUploadProgress(0)
        setPreviewUrl(null)
        setSelectedFile(null)
      }, 3000)
    } catch (error: any) {
      console.error('Upload failed:', error)
      setUploadStatus('error')
      setErrorMessage(error.message || '上传失败，请重试')
    } finally {
      setIsUploading(false)
    }
  }

  const removeFile = () => {
    if (previewUrl) {
      URL.revokeObjectURL(previewUrl)
    }
    setPreviewUrl(null)
    setSelectedFile(null)
    setUploadStatus('idle')
    setUploadProgress(0)
  }

  if (compact) {
    return (
      <div className="space-y-2">
        <input
          ref={fileInputRef}
          type="file"
          accept="video/*"
          className="hidden"
          onChange={(e) => e.target.files?.[0] && handleFileSelect(e.target.files[0])}
        />
        <button
          onClick={() => fileInputRef.current?.click()}
          disabled={isUploading || jobActive}
          className="w-full px-3 py-2 bg-blue-600 hover:bg-blue-700 text-white text-sm rounded-lg font-medium transition disabled:opacity-50 flex items-center justify-center gap-2"
        >
          <Upload className="h-4 w-4" />
          上传视频
        </button>
      </div>
    )
  }

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      className="space-y-4"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* 视频预览区域 */}
        <AnimatePresence>
          {previewUrl ? (
            <motion.div
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: 1, scale: 1 }}
              exit={{ opacity: 0, scale: 0.9 }}
              className="relative bg-slate-100 rounded-lg overflow-hidden"
            >
              <video
                src={previewUrl}
                className="w-full h-40 object-cover"
                controls
                preload="metadata"
              />
              <button
                type="button"
                onClick={removeFile}
                className="absolute top-2 right-2 p-1 bg-black/50 hover:bg-black/70 text-white rounded-full transition"
              >
                <X className="h-4 w-4" />
              </button>

              {selectedFile && (
                <div className="absolute bottom-0 left-0 right-0 bg-black/70 text-white p-3">
                  <div className="flex items-center gap-4 text-sm">
                    <div className="flex items-center gap-1">
                      <FileVideo className="h-4 w-4" />
                      <span>{selectedFile.name}</span>
                    </div>
                    <div className="flex items-center gap-1">
                      <HardDrive className="h-4 w-4" />
                      <span>{formatFileSize(selectedFile.size)}</span>
                    </div>
                  </div>
                </div>
              )}
            </motion.div>
          ) : (
            <div
              onClick={() => fileInputRef.current?.click()}
              className="border-2 border-dashed border-slate-300 rounded-lg p-8 text-center cursor-pointer hover:border-blue-400 hover:bg-blue-50/50 transition group"
            >
              <Upload className="h-8 w-8 text-slate-400 group-hover:text-blue-500 mx-auto mb-2" />
              <p className="text-sm text-slate-600">
                点击选择视频文件
              </p>
              <p className="text-xs text-slate-400 mt-1">
                支持 MP4, MOV, AVI 等格式
              </p>
            </div>
          )}
        </AnimatePresence>

        <input
          ref={fileInputRef}
          type="file"
          accept="video/*"
          className="hidden"
          onChange={(e) => e.target.files?.[0] && handleFileSelect(e.target.files[0])}
        />

        {/* 或者使用URL */}
        {!previewUrl && (
          <div className="relative">
            <input
              type="text"
              value={videoUrl}
              onChange={(e) => setVideoUrl(e.target.value)}
              placeholder="或输入视频URL..."
              className="w-full px-4 py-2 pr-10 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-transparent outline-none transition"
              disabled={isUploading || !!currentJob}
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
              className="bg-red-50 border border-red-200 rounded-lg p-3 flex items-start gap-2 text-red-700"
            >
              <AlertCircle className="h-5 w-5 shrink-0 mt-0.5" />
              <div>
                <p className="text-sm font-medium">上传失败</p>
                <p className="text-xs mt-1">{errorMessage}</p>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* 上传进度 */}
        <AnimatePresence>
          {uploadStatus === 'uploading' && (
            <motion.div
              initial={{ opacity: 0, height: 0 }}
              animate={{ opacity: 1, height: 'auto' }}
              exit={{ opacity: 0, height: 0 }}
              className="bg-blue-50 border border-blue-200 rounded-lg p-4"
            >
              <div className="flex items-center justify-between mb-2">
                <span className="text-sm font-medium text-blue-700">上传中...</span>
                <span className="text-sm text-blue-600">{uploadProgress.toFixed(0)}%</span>
              </div>
              <div className="w-full bg-blue-200 rounded-full h-2 overflow-hidden">
                <motion.div
                  className="h-full bg-blue-600"
                  initial={{ width: 0 }}
                  animate={{ width: `${uploadProgress}%` }}
                  transition={{ duration: 0.3 }}
                />
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* 成功状态 */}
        <AnimatePresence>
          {uploadStatus === 'success' && (
            <motion.div
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -10 }}
              className="bg-green-50 border border-green-200 rounded-lg p-4 flex items-center gap-3"
            >
              <CheckCircle className="h-6 w-6 text-green-600" />
              <div>
                <p className="text-sm font-medium text-green-800">
                  上传成功！
                </p>
                <p className="text-xs text-green-600 mt-1">
                  视频已开始处理，您可以查看处理进度
                </p>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* 提交按钮 */}
        <button
          type="submit"
          disabled={isUploading || !!currentJob || (!videoUrl && !selectedFile)}
          className="w-full px-4 py-2.5 bg-blue-600 hover:bg-blue-700 text-white rounded-lg font-medium transition disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
        >
          {isUploading ? (
            <>
              <div className="h-4 w-4 border-2 border-white/30 border-t-white rounded-full animate-spin" />
              处理中...
            </>
          ) : currentJob ? (
            <>
              <CheckCircle className="h-4 w-4" />
              任务进行中
            </>
          ) : (
            <>
              <Upload className="h-4 w-4" />
              开始处理
            </>
          )}
        </button>
      </form>
    </motion.div>
  )
}
