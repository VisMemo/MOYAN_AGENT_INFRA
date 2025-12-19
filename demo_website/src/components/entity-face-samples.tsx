import { Button, Chip, Modal, ModalBody, ModalContent, ModalHeader, Skeleton, useDisclosure } from "@nextui-org/react"
import { useMemo, useState } from "react"
import { FaceSample } from "../lib/types"

export function EntityFaceSamples({
  samples,
  isLoading,
  error
}: {
  samples: FaceSample[]
  isLoading: boolean
  error?: string
}) {
  const { isOpen, onOpen, onClose } = useDisclosure()
  const [active, setActive] = useState<FaceSample | null>(null)
  const [brokenIds, setBrokenIds] = useState<Set<string>>(new Set())
  const safeSamples = useMemo(() => (Array.isArray(samples) ? samples.filter(s => !!s.evidenceId) : []), [samples])
  const preview = safeSamples.slice(0, 6)

  if (!isLoading && error) {
    return (
      <div className="rounded-lg border border-dashed border-red-500/20 bg-red-500/5 px-3 py-3">
        <p className="text-xs text-red-200">人脸样本加载失败：{error}</p>
        {String(error).includes("404") ? (
          <p className="text-[11px] text-zinc-500 mt-1">
            常见原因：后端没重启/版本不一致（memory: `GET /graph/v0/entities/:id/evidences`，ops: `GET /media/faces/:evidence.jpg`）。
          </p>
        ) : null}
      </div>
    )
  }

  if (!isLoading && safeSamples.length === 0) {
    return (
      <div className="rounded-lg border border-dashed border-white/10 bg-white/5 px-3 py-3">
        <p className="text-xs text-zinc-500">暂无人脸样本：该实体可能不是人物，或未生成/写入 face evidence。</p>
        <p className="text-[11px] text-zinc-600 mt-1">提示：确认本次 ingest 开启了人脸检测，并且 `.artifacts/.../evidence_media/faces` 有输出。</p>
      </div>
    )
  }

  return (
    <>
      <div className="flex items-center justify-between">
        <p className="text-xs uppercase tracking-[0.2em] text-white/60">人脸样本</p>
        <Chip size="sm" variant="flat" color="secondary">
          {safeSamples.length}
        </Chip>
      </div>
      <div className="grid grid-cols-3 gap-2">
        {isLoading ? (
          <>
            <Skeleton className="rounded-md h-16 bg-white/10" />
            <Skeleton className="rounded-md h-16 bg-white/10" />
            <Skeleton className="rounded-md h-16 bg-white/10" />
          </>
        ) : null}
        {!isLoading
          ? preview.map(sample => (
              <button
                key={sample.evidenceId}
                className="group relative overflow-hidden rounded-md border border-white/10 bg-black/20 aspect-square"
                onClick={() => {
                  setActive(sample)
                  onOpen()
                }}
              >
                <div className="absolute inset-0 flex items-center justify-center text-[10px] text-zinc-500">
                  {brokenIds.has(sample.evidenceId) ? "image missing" : null}
                </div>
                <img
                  src={sample.imageUrl}
                  alt={sample.label}
                  className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-[1.03]"
                  loading="lazy"
                  onError={() => setBrokenIds(prev => new Set(prev).add(sample.evidenceId))}
                />
                <div className="absolute inset-0 bg-gradient-to-t from-black/60 via-black/0 to-black/0 opacity-0 group-hover:opacity-100 transition-opacity" />
                {typeof sample.time === "number" ? (
                  <div className="absolute bottom-1 left-1 rounded bg-black/60 px-1.5 py-0.5 text-[10px] font-mono text-white/80">
                    t≈{sample.time.toFixed(1)}s
                  </div>
                ) : null}
              </button>
            ))
          : null}
        {!isLoading && safeSamples.length > preview.length ? (
          <Button
            size="sm"
            variant="bordered"
            className="col-span-3 border-white/10 text-white/80"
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
              <span className="text-sm font-semibold text-zinc-200">Face Evidence</span>
              {active ? (
                <Chip size="sm" variant="flat" color="secondary">
                  {active.label}
                </Chip>
              ) : null}
            </div>
          </ModalHeader>
          <ModalBody className="pb-6">
            {active ? (
              <div className="space-y-3">
                <div className="overflow-hidden rounded-lg border border-white/10 bg-black/30">
                  <img src={active.imageUrl} alt={active.label} className="w-full object-contain max-h-[420px]" />
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[11px] text-zinc-500 font-mono">EVIDENCE: {active.evidenceId}</span>
                  {typeof active.time === "number" ? (
                    <span className="text-[11px] text-zinc-400 font-mono">t≈{active.time.toFixed(1)}s</span>
                  ) : null}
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
