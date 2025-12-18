import { Chip } from "@nextui-org/react"
import { TimeSlice } from "../../lib/types"

export function TimelineLegend({ timeslices }: { timeslices: TimeSlice[] }) {
  if (!timeslices.length) {
    return <span className="text-xs text-zinc-500">等待时间轴</span>
  }
  return (
    <div className="flex flex-wrap gap-2">
      {timeslices.map(item => (
        <Chip key={item.id} size="sm" variant="flat" color="secondary">
          {item.label} {formatRange(item.start, item.end)}
        </Chip>
      ))}
    </div>
  )
}

function formatRange(start: number | null, end: number | null) {
  if (start === null && end === null) return ""
  const s = start ?? "?"
  const e = end ?? "?"
  return `(${s}s - ${e}s)`
}
