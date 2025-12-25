import { GraphEdge, GraphNode, GraphPayload, GraphNodeKind, QuestionTurn, SearchResult, TimeSlice } from "./types"

export function buildMockGraph(): GraphPayload {
  const nodes: GraphNode[] = [
    { id: "seg_0", label: "Clip 0", kind: "segment", time: 0, detail: "Drone enters lobby", metadata: { start: 0, end: 12 } },
    { id: "seg_1", label: "Clip 1", kind: "segment", time: 14, detail: "Conversation at desk", metadata: { start: 14, end: 26 } },
    { id: "seg_2", label: "Clip 2", kind: "segment", time: 30, detail: "Box drop-off", metadata: { start: 30, end: 48 } },
    { id: "ent_a", label: "Alice", kind: "entity", time: 15, detail: "Person with red jacket", metadata: { type: "person" } },
    { id: "ent_b", label: "Bob", kind: "entity", time: 32, detail: "Delivery staff", metadata: { type: "person" } },
    { id: "place_lobby", label: "Lobby", kind: "place", time: 2, detail: "Front entrance" },
    { id: "event_greet", label: "Greeting", kind: "event", time: 16, detail: "Alice greets receptionist" },
    { id: "event_drop", label: "Package drop", kind: "event", time: 34, detail: "Bob leaves package at desk" },
    { id: "utt_1", label: "Utterance", kind: "utterance", time: 17, detail: "\"Hi, I'm here to check in.\"" },
    { id: "evid_face_a", label: "Face: Alice", kind: "evidence", time: 15, detail: "Face embedding" },
    { id: "evid_face_b", label: "Face: Bob", kind: "evidence", time: 32, detail: "Face embedding" }
  ]

  const edges: GraphEdge[] = [
    { id: "edge_seg0_seg1", source: "seg_0", target: "seg_1", label: "NEXT_SEGMENT" },
    { id: "edge_seg1_seg2", source: "seg_1", target: "seg_2", label: "NEXT_SEGMENT" },
    { id: "edge_seg1_event", source: "seg_1", target: "event_greet", label: "CONTAINS_EVENT" },
    { id: "edge_seg2_event", source: "seg_2", target: "event_drop", label: "CONTAINS_EVENT" },
    { id: "edge_event_place", source: "event_greet", target: "place_lobby", label: "LOCATED_IN" },
    { id: "edge_event_entity", source: "event_greet", target: "ent_a", label: "INVOLVES" },
    { id: "edge_event_entity_b", source: "event_drop", target: "ent_b", label: "INVOLVES" },
    { id: "edge_event_utterance", source: "event_greet", target: "utt_1", label: "CONTAINS_UTTERANCE" },
    { id: "edge_ent_face_a", source: "ent_a", target: "evid_face_a", label: "HAS_EVIDENCE" },
    { id: "edge_ent_face_b", source: "ent_b", target: "evid_face_b", label: "HAS_EVIDENCE" }
  ]

  const timeslices: TimeSlice[] = [
    { id: "ts_early", label: "Arrival", start: 0, end: 12 },
    { id: "ts_mid", label: "Check-in", start: 12, end: 24 },
    { id: "ts_late", label: "Drop-off", start: 30, end: 48 }
  ]

  return {
    nodes,
    edges,
    timeslices,
    summary: "One visitor (Alice) checks in at lobby and later a delivery staff (Bob) drops a package."
  }
}

export function buildMockQA(): QuestionTurn[] {
  const now = Date.now()
  return [
    {
      id: "q1",
      question: "谁在前台出现？",
      answer: "片段显示 Alice 在 lobby 前台打招呼，并说明要办理登记。",
      relatedNodeIds: ["event_greet", "ent_a", "place_lobby"],
      createdAt: now - 120000
    },
    {
      id: "q2",
      question: "包裹是什么时候被送到的？",
      answer: "大约在 34s 左右，Bob 将包裹放在前台。",
      relatedNodeIds: ["event_drop", "ent_b", "seg_2"],
      createdAt: now - 60000
    }
  ]
}

export function buildMockSearch(): SearchResult {
  return {
    hits: [
      {
        id: "mock-hit-1",
        score: 0.42,
        entry: {
          id: "mock-entry-1",
          kind: "semantic",
          modality: "text",
          contents: ["Alice 在前台说她要办理登记。"],
          metadata: { run_id: "Jian.mp4", timestamp: 16.2 }
        }
      },
      {
        id: "mock-hit-2",
        score: 0.31,
        entry: {
          id: "mock-entry-2",
          kind: "semantic",
          modality: "audio",
          contents: ["Bob 把包裹放在前台。"],
          metadata: { run_id: "Jian.mp4", timestamp: 34.1 }
        }
      }
    ],
    hints: "mock search results",
    trace: {}
  }
}
