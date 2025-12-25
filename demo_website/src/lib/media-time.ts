export function coerceNumber(val: unknown): number | null {
  if (typeof val === "number" && Number.isFinite(val)) return val
  if (typeof val === "string") {
    const n = Number(val)
    if (!Number.isNaN(n)) return n
  }
  return null
}

export function resolveEvidenceMediaTime({
  offset,
  segmentStart,
  segmentEnd
}: {
  offset: unknown
  segmentStart?: unknown
  segmentEnd?: unknown
}): number | null {
  const off = coerceNumber(offset)
  if (off === null) return null
  const start = coerceNumber(segmentStart)
  const end = coerceNumber(segmentEnd)

  if (typeof start === "number" && typeof end === "number" && end > start) {
    const duration = end - start
    if (off >= 0 && off <= duration + 0.5) return start + off
    return off
  }

  if (typeof start === "number" && start > 0) {
    if (off >= 0 && off <= start) return start + off
  }

  return off
}
