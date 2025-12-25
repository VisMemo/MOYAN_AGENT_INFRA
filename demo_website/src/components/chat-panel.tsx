import { Button, Card, CardBody, CardHeader, Divider, Input, ScrollShadow } from "@nextui-org/react"
import { FormEvent, useState } from "react"
import { GraphNode, QuestionTurn } from "../lib/types"

export function ChatPanel({
  questions,
  onAsk,
  selected,
  className
}: {
  questions: QuestionTurn[]
  onAsk: ({ question }: { question: string }) => Promise<void>
  selected: GraphNode | null
  className?: string
}) {
  const [text, setText] = useState("")
  async function handleSubmit(e: FormEvent) {
    e.preventDefault()
    if (!text.trim()) return
    await onAsk({ question: text })
    setText("")
  }

  return (
    <Card className={`bg-zinc-900/50 backdrop-blur-md border border-white/10 flex flex-col shadow-lg ${className ?? ""}`.trim()}>
      <CardHeader className="text-sm font-semibold text-zinc-200">图谱问答（LLM）</CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="flex flex-1 flex-col gap-3">
        <ScrollShadow className="flex-1 space-y-3 pr-1">
          {questions.length === 0 ? (
            <p className="text-xs text-zinc-500">输入问题，基于已加载的图谱给出答案。</p>
          ) : (
            questions.map(item => (
              <div key={item.id} className="rounded-lg border border-white/10 bg-white/5 p-3">
                <p className="text-xs uppercase tracking-[0.15em] text-zinc-500">问题</p>
                <p className="text-sm text-zinc-200">{item.question}</p>
                <Divider className="my-2 border-white/10" />
                <p className="text-xs uppercase tracking-[0.15em] text-zinc-500">回答</p>
                <p className="text-sm text-zinc-300 leading-relaxed">{item.answer}</p>
                {item.relatedNodeIds?.length ? (
                  <p className="text-[11px] text-zinc-600 mt-2 font-mono">REL: {item.relatedNodeIds.join(", ")}</p>
                ) : null}
              </div>
            ))
          )}
        </ScrollShadow>
        <form onSubmit={handleSubmit} className="space-y-2">
          <Input
            placeholder="例如：谁在 30s 附近出现？"
            value={text}
            onChange={e => setText(e.target.value)}
            description={selected ? `当前选中: ${selected.label}` : "可选节点后提问获取上下文"}
            classNames={{
              inputWrapper: "bg-white/5 border border-white/10 text-zinc-200"
            }}
          />
          <Button color="primary" type="submit" fullWidth>
            询问
          </Button>
        </form>
      </CardBody>
    </Card>
  )
}
