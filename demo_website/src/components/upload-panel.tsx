import { Button, Card, CardBody, CardHeader, Input, Progress } from "@nextui-org/react"
import { useState } from "react"
import { getDemoConfig } from "../lib/config"
import { UploadResult } from "../lib/types"

export function UploadPanel({
  onUpload,
  onStartJob,
  onPurge,
  upload,
  isUploading,
  isJobRunning,
  isPurging
}: {
  onUpload: ({ path, runId }: { path: string; runId?: string }) => Promise<void>
  onStartJob: () => Promise<void>
  onPurge: ({ sourceId }: { sourceId: string }) => Promise<void>
  upload: UploadResult | null
  isUploading: boolean
  isJobRunning: boolean
  isPurging: boolean
}) {
  const cfg = getDemoConfig()
  const [path, setPath] = useState(cfg.defaultVideoPath)
  const [runId, setRunId] = useState(cfg.defaultRunId)
  const sourceId = runId.trim() || inferSourceId({ videoPath: path })

  return (
    <Card className="bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg">
      <CardHeader className="text-sm font-semibold text-zinc-200">选择视频路径（服务器可访问）</CardHeader>
      <CardBody className="space-y-3 text-sm text-white/80">
        <Input
          type="text"
          label="视频路径"
          value={path}
          onChange={e => setPath(e.target.value)}
          disabled={isUploading || isJobRunning}
          classNames={{
            inputWrapper: "bg-white/5 border border-white/10"
          }}
          placeholder="/home/xxx/demo/data/Jian.mp4"
        />
        <Input
          type="text"
          label="Run ID（任务ID / source_id）"
          value={runId}
          onChange={e => setRunId(e.target.value)}
          disabled={isUploading || isJobRunning}
          classNames={{ inputWrapper: "bg-white/5 border border-white/10" }}
        />
        <div className="text-[11px] text-zinc-500">
          <span className="font-mono">source_id</span>（图查询过滤）优先使用 Run ID；为空时回退到路径末尾文件名：{" "}
          <span className="font-mono text-zinc-300">{sourceId || "N/A"}</span>
        </div>
        <div className="flex items-center gap-2">
          <Button
            color="secondary"
            size="sm"
            variant="bordered"
            onClick={async () => {
              setPath(cfg.defaultVideoPath)
              setRunId(cfg.defaultRunId)
              await onUpload({ path: cfg.defaultVideoPath, runId: cfg.defaultRunId })
            }}
            isLoading={isUploading}
          >
            使用示例路径
          </Button>
          <Button
            size="sm"
            color="primary"
            onClick={async () => {
              await onUpload({ path, runId })
            }}
            isLoading={isUploading}
          >
            确认源
          </Button>
          <Button size="sm" color="success" isDisabled={!upload || isJobRunning} onClick={onStartJob}>
            开始构建图谱
          </Button>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            color="warning"
            variant="bordered"
            isLoading={isPurging}
            isDisabled={!sourceId || isJobRunning}
            onClick={async () => {
              await onPurge({ sourceId })
            }}
          >
            清理当前 source_id
          </Button>
        </div>
        {upload ? (
          <div className="rounded-lg border border-white/10 bg-white/5 px-3 py-2">
            <p className="text-xs uppercase tracking-[0.15em] text-zinc-500">待处理文件</p>
            <p className="text-sm text-zinc-200">{upload.filename || "未命名"}</p>
            <p className="text-xs text-zinc-500 font-mono break-all">PATH: {upload.uploadId}</p>
          </div>
        ) : (
          <p className="text-xs text-white/60">请输入服务器本地路径（如 demo/data/Jian.mp4），然后点击“确认源”。</p>
        )}
        {isUploading ? <Progress size="sm" isIndeterminate aria-label="uploading" /> : null}
      </CardBody>
    </Card>
  )
}

function inferSourceId({ videoPath }: { videoPath: string }) {
  const p = (videoPath || "").trim()
  if (!p) return ""
  const parts = p.split("/").filter(Boolean)
  return parts[parts.length - 1] || ""
}
