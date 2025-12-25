import { Button, Chip, Modal, ModalBody, ModalContent, ModalHeader, Skeleton, useDisclosure } from "@nextui-org/react"
import { useMemo, useState } from "react"
import { VoiceSample } from "../lib/types"

export function EntityVoiceSamples({
  samples,
  isLoading,
  error
}: {
  samples: VoiceSample[]
  isLoading: boolean
  error?: string
}) {
  const { isOpen, onOpen, onClose } = useDisclosure()
  const [active, setActive] = useState<VoiceSample | null>(null)
  const safeSamples = useMemo(() => (Array.isArray(samples) ? samples.filter(s => !!s.evidenceId) : []), [samples])
  const preview = safeSamples.slice(0, 4)

  if (!isLoading && error) {
    return (
      <div className="rounded-lg border border-dashed border-red-500/20 bg-red-500/5 px-3 py-3">
        <p className="text-xs text-red-200">语音样本加载失败：{error}</p>
        {String(error).includes("404") ? (
          <p className="text-[11px] text-zinc-500 mt-1">
            常见原因：后端未生成音频切片，或 ops 服务未重启（`GET /media/voices/:evidence.wav`）。
          </p>
        ) : null}
      </div>
    )
  }

  if (!isLoading && safeSamples.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-white/10 bg-white/5 px-3 py-3">
        <p className="text-xs text-zinc-500">暂无语音样本：该实体可能没有 voice evidence 或 speaker diarization 未开启。</p>
        <p className="text-[11px] text-zinc-600 mt-1">提示：确认 `.artifacts/.../evidence_media/voices` 有输出。</p>
      </div>
    )
  }

  return (
    <>
      <div className="flex items-center justify-between">
        <p className="text-xs uppercase tracking-[0.2em] text-white/60">语音样本</p>
        <Chip size="sm" variant="flat" color="primary">
          {safeSamples.length}
        </Chip>
      </div>
      <div className="space-y-2">
        {isLoading ? (
          <>
            <Skeleton className="rounded-md h-16 bg-white/10" />
            <Skeleton className="rounded-md h-16 bg-white/10" />
          </>
        ) : null}
        {!isLoading
          ? preview.map(sample => (
              <button
                key={sample.evidenceId}
                className="w-full text-left rounded-md border border-white/10 bg-black/30 px-2 py-2 hover:bg-black/40 transition"
                onClick={() => {
                  setActive(sample)
                  onOpen()
                }}
              >
                <div className="flex items-center justify-between text-[10px] text-zinc-500">
                  <span>{sample.speaker || "speaker"}</span>
                  <span>{formatRange(sample)}</span>
                </div>
                <p className="mt-1 text-xs text-zinc-200 line-clamp-2">{sample.text || "..."}</p>
                <audio controls preload="none" src={sample.audioUrl} className="mt-2 w-full" />
              </button>
            ))
          : null}
        {!isLoading && safeSamples.length > preview.length ? (
          <Button
            size="sm"
            variant="bordered"
            className="border-white/10 text-white/80"
            onClick={() => {
              setActive(preview[0] || null)
              onOpen()
            }}
          >
            查看全部（+{safeSamples.length - preview.length}）
          </Button>
        ) : null}
      </div>

      <Modal isOpen={isOpen} onClose={onClose} size="lg" backdrop="blur">
        <ModalContent className="bg-zinc-950/95 border border-white/10">
          <ModalHeader className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-zinc-200">Voice Evidence</span>
              {active ? (
                <Chip size="sm" variant="flat" color="primary">
                  {active.speaker || "speaker"}
                </Chip>
              ) : null}
            </div>
          </ModalHeader>
          <ModalBody className="pb-6">
            {active ? (
              <div className="space-y-3">
                <div className="rounded-lg border border-white/10 bg-black/30 p-3">
                  <div className="flex items-center justify-between text-[11px] text-zinc-500">
                    <span>EVIDENCE: {active.evidenceId}</span>
                    <span>{formatRange(active)}</span>
                  </div>
                  <p className="mt-2 text-sm text-zinc-200">{active.text || "..."}</p>
                  <audio controls preload="none" src={active.audioUrl} className="mt-3 w-full" />
                </div>
              </div>
            ) : (
              <p className="text-sm text-zinc-400">未选择样本</p>
            )}
          </ModalBody>
        </ModalContent>
      </Modal>
    </>
  )
}

function formatRange(sample: VoiceSample) {
  const start = typeof sample.start === "number" ? sample.start : null
  const end = typeof sample.end === "number" ? sample.end : null
  if (start !== null && end !== null) return `${start.toFixed(1)}s-${end.toFixed(1)}s`
  if (start !== null) return `${start.toFixed(1)}s`
  return "time n/a"
}
