import { Button, Chip, Popover, PopoverContent, PopoverTrigger } from "@nextui-org/react"
import { TimeSlice } from "../../lib/types"

export function TimelineLegend({ timeslices }: { timeslices: TimeSlice[] }) {
  if (!timeslices.length) {
    return <span className="text-xs text-zinc-500">等待时间轴</span>
  }
  const sorted = [...timeslices].sort((a, b) => (a.start ?? 0) - (b.start ?? 0))
  const rangeStart = sorted[0]?.start ?? null
  const rangeEnd = sorted[sorted.length - 1]?.end ?? null
  const preview = sorted.slice(0, 6)
  return (
    <Popover placement="bottom-end">
      <PopoverTrigger>
        <Button size="sm" variant="flat" className="bg-white/5 text-zinc-200">
          时间片 {timeslices.length} {formatRange(rangeStart, rangeEnd)}
        </Button>
      </PopoverTrigger>
      <PopoverContent className="bg-zinc-950/90 border border-white/10 shadow-xl">
        <div className="p-3 space-y-2">
          <div className="flex items-center justify-between gap-3">
            <p className="text-xs uppercase tracking-[0.2em] text-white/60">TimeSlices</p>
            <Chip size="sm" variant="flat" color="secondary">
              {timeslices.length}
            </Chip>
          </div>
          <div className="flex flex-wrap gap-2">
            {preview.map(item => (
              <Chip key={item.id} size="sm" variant="flat" color="secondary">
                {item.label} {formatRange(item.start, item.end)}
              </Chip>
            ))}
            {timeslices.length > preview.length ? (
              <Chip size="sm" variant="bordered" className="border-white/15 text-white/70">
                +{timeslices.length - preview.length}
              </Chip>
            ) : null}
          </div>
          <div className="max-h-[280px] overflow-auto pr-1">
            <div className="grid gap-2">
              {sorted.map(item => (
                <div key={item.id} className="flex items-center justify-between gap-3 rounded-md bg-white/5 px-2 py-1.5">
                  <span className="text-xs text-white/80">{item.label}</span>
                  <span className="text-[11px] text-zinc-400 font-mono">{formatRange(item.start, item.end)}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </PopoverContent>
    </Popover>
  )
}

function formatRange(start: number | null, end: number | null) {
  if (start === null && end === null) return ""
  const s = start ?? "?"
  const e = end ?? "?"
  return `(${s}s - ${e}s)`
}
