import { Button, Card, CardBody, CardHeader, Chip, Divider, Progress } from "@nextui-org/react"
import { JobInfo } from "../lib/types"

export function JobStatus({
  job,
  isPolling,
  onRefreshGraph,
  isFetchingGraph,
  isExpanding
}: {
  job: JobInfo
  isPolling: boolean
  onRefreshGraph: () => Promise<void>
  isFetchingGraph: boolean
  isExpanding: boolean
}) {
  const color = job.status === "succeeded" ? "success" : job.status === "failed" ? "danger" : "warning"
  const label = statusLabel(job.status)

  return (
    <Card className="bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg">
      <CardHeader className="flex items-center justify-between text-sm font-semibold text-zinc-200">
        <span>作业状态</span>
        <Chip size="sm" color={color as any} variant="flat">
          {label}
        </Chip>
      </CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="space-y-3 text-sm text-white/75">
        <div className="flex items-center justify-between">
          <span>Job ID</span>
          <span className="text-zinc-400 font-mono text-xs">{job.jobId || "N/A"}</span>
        </div>
        <div className="flex items-center justify-between">
          <span>状态</span>
          <span className="text-zinc-400">{label}</span>
        </div>
        {job.error ? <p className="text-xs text-red-300">错误: {job.error}</p> : null}
        {isPolling ? <Progress size="sm" isIndeterminate aria-label="polling" /> : null}
        {isExpanding ? <Progress size="sm" isIndeterminate aria-label="expanding" /> : null}
        <Button
          size="sm"
          color="primary"
          variant="flat"
          onClick={onRefreshGraph}
          isLoading={isFetchingGraph}
          isDisabled={job.status !== "succeeded"}
        >
          刷新图谱
        </Button>
      </CardBody>
    </Card>
  )
}

function statusLabel(status: JobInfo["status"]): string {
  if (status === "running") return "运行中"
  if (status === "succeeded") return "成功"
  if (status === "failed") return "失败"
  return "未开始"
}
