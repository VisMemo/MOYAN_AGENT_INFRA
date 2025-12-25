import { GraphNode } from "./types"

export const UNKNOWN_SPEAKER_TAG = "unknown_speaker"

export function getUtteranceSpeakerTag(utterance: GraphNode): string | null {
  const meta = utterance.metadata && typeof utterance.metadata === "object" ? (utterance.metadata as any) : {}
  const tag =
    meta.speaker_track_id ??
    meta.speaker_id ??
    meta.speaker ??
    meta.voice_id ??
    meta.voice_tag ??
    meta.speakerTag ??
    null
  if (tag === null || tag === undefined) return null
  const s = String(tag).trim()
  return s ? s : null
}

export function normalizeSpeakerTag(raw: unknown): string | null {
  if (raw === null || raw === undefined) return null
  const s = String(raw).trim()
  if (!s) return null
  if (s === UNKNOWN_SPEAKER_TAG) return s
  if (s.startsWith("voice_")) return s
  if (/^\d+$/.test(s)) return `voice_${s}`
  return `voice_${s}`
}

export function buildPersonEntityId(tenantId: string, speakerTag: string): string {
  const tenant = tenantId?.trim() || "default"
  if (speakerTag === UNKNOWN_SPEAKER_TAG) return `person::${tenant}::unknown_speaker`
  return `person::${tenant}::${speakerTag}`
}
