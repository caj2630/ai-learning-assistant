import { Button, Card, Empty, ErrorText, Loading, SectionTitle } from '../ui'
import type { Recommendation } from '../../types'

export function AiAdviceCard({
  recommendation,
  isLoading,
  error,
  isAdopting,
  onAdopt,
}: {
  recommendation?: Recommendation
  isLoading: boolean
  error: unknown
  isAdopting: boolean
  onAdopt: (recId: number, taskId: number) => void
}) {
  const items = recommendation?.items ?? []

  return (
    <Card>
      <SectionTitle
        action={
          recommendation && (
            <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-500">
              {recommendation.generated_by === 'llm' ? 'AI 生成' : '规则兜底'}
            </span>
          )
        }
      >
        AI 学习建议
      </SectionTitle>

      {isLoading && <Loading />}
      <ErrorText error={error} />

      {!isLoading && items.length === 0 && (
        <Empty>暂无推荐：先创建考试与计划，或今天没有待办任务。</Empty>
      )}

      {items.length > 0 && (
        <ul className="space-y-3">
          {items.map((item) => {
            const active = item.status === 'active'
            return (
              <li key={item.task_id} className="rounded-xl border border-slate-200/80 p-3">
                <p className="text-sm font-medium text-slate-800">{item.title}</p>
                <p className="mt-1 text-xs leading-relaxed text-slate-500">{item.reason}</p>
                <div className="mt-2 flex items-center gap-2">
                  <Button
                    className="px-2.5 py-1 text-xs"
                    disabled={!active || isAdopting}
                    onClick={() => recommendation && onAdopt(recommendation.id, item.task_id)}
                  >
                    {item.status === 'adopted' ? '已采纳' : '采纳建议'}
                  </Button>
                  {item.status === 'skipped' && (
                    <span className="text-[11px] text-slate-400">已跳过</span>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
