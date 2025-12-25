import { Button, Card, CardBody, CardHeader, Chip, Divider } from "@nextui-org/react"
import { QuickAnswerState } from "../lib/types"

const QUICK_QUESTIONS = [
  { id: "speech_ai", label: "我提到“人工智能”是在什么时候？" },
  { id: "object_red_cup", label: "画面里出现过红色的杯子吗？" },
  { id: "arrive_home", label: "我回家后做的第一件事是什么？" },
  { id: "use_phone", label: "我昨天玩手机玩了多久？" }
] as const

type QuickQuestionId = typeof QUICK_QUESTIONS[number]["id"]

export function QuickQuestionPanel({
  answer,
  isRunning,
  onRun,
  onSelectNode,
  className
}: {
  answer: QuickAnswerState | null
  isRunning: boolean
  onRun: (id: QuickQuestionId) => void
  onSelectNode: (id: string) => void
  className?: string
}) {
  return (
    <Card className={`bg-zinc-900/50 backdrop-blur-md border border-white/10 shadow-lg ${className || ""}`}>
      <CardHeader className="flex items-center justify-between text-sm text-zinc-200">
        <span className="font-semibold">快速问题（L1/L2）</span>
        <Chip size="sm" variant="flat" color="primary">{isRunning ? "查询中" : "就绪"}</Chip>
      </CardHeader>
      <Divider className="border-white/10" />
      <CardBody className="space-y-3 text-sm text-white/75">
        <div className="grid gap-2">
          {QUICK_QUESTIONS.map(q => (
            <Button
              key={q.id}
              size="sm"
              variant="flat"
              className="justify-start bg-white/5 text-white/80"
              isDisabled={isRunning}
              onPress={() => onRun(q.id)}
            >
              {q.label}
            </Button>
          ))}
        </div>

        <div className="rounded-lg border border-white/10 bg-black/20 p-2">
          <p className="text-xs uppercase tracking-wider text-zinc-500">结果</p>
          {answer ? (
            <div className="space-y-2 pt-2">
              <div>
                <p className="text-sm font-medium text-white">{answer.title}</p>
                {answer.summary ? (
                  <p className="text-[11px] text-zinc-500">{answer.summary}</p>
                ) : null}
                {answer.error ? (
                  <p className="text-[11px] text-rose-400">{answer.error}</p>
                ) : null}
              </div>
              {answer.items.length ? (
                <div className="space-y-2">
                  {answer.items.map(item => (
                    <button
                      key={item.id}
                      type="button"
                      className="w-full rounded-md border border-white/10 bg-white/5 px-2 py-1 text-left text-[12px] text-white/80 hover:border-white/20"
                      onClick={() => item.targetId && onSelectNode(item.targetId)}
                      disabled={!item.targetId}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="line-clamp-1">{item.title}</span>
                        {item.time !== null && item.time !== undefined ? (
                          <span className="text-[10px] text-zinc-500">{item.time.toFixed(1)}s</span>
                        ) : null}
                      </div>
                      {item.detail ? (
                        <div className="text-[10px] text-zinc-500">{item.detail}</div>
                      ) : null}
                    </button>
                  ))}
                </div>
              ) : (
                <p className="text-[11px] text-zinc-500">暂无结果</p>
              )}
            </div>
          ) : (
            <p className="pt-2 text-[11px] text-zinc-500">点击上方问题以生成结果。</p>
          )}
        </div>
      </CardBody>
    </Card>
  )
}
