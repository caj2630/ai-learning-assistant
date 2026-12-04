import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import type { Recommendation } from '../types'
import { Button, Card, Empty, ErrorText, Loading, SectionTitle } from '../components/ui'

export function RecommendationsPage() {
  const queryClient = useQueryClient()
  const [error, setError] = useState<unknown>(null)

  const recommendationQuery = useQuery({
    queryKey: ['recommendations', 'today'],
    queryFn: () => api<Recommendation>('/api/recommendations/today'),
  })

  async function act(recId: number, taskId: number, action: 'adopt' | 'skip') {
    setError(null)
    try {
      await api(`/api/recommendations/${recId}/${action}`, {
        method: 'POST',
        body: JSON.stringify({ task_id: taskId }),
      })
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['recommendations'] }),
        queryClient.invalidateQueries({ queryKey: ['plan'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ])
    } catch (err) {
      setError(err)
    }
  }

  const data = recommendationQuery.data

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">今日推荐</h1>
        {data && (
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600">
            {data.generated_by === 'llm' ? 'AI 生成' : '规则兜底'}
          </span>
        )}
      </div>

      <Card>
        <SectionTitle>{data ? `${data.for_date} 的学习建议` : '学习建议'}</SectionTitle>
        {recommendationQuery.isLoading && <Loading />}
        <ErrorText error={error} />
        <ErrorText error={recommendationQuery.error} />
        {data && data.items.length === 0 && (
          <Empty>暂无推荐：先创建考试与计划，或今天没有待办任务。</Empty>
        )}
        <ul className="space-y-3">
          {data?.items.map((item) => (
            <li
              key={item.task_id}
              className="rounded-lg border border-slate-200 p-3"
            >
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-medium text-slate-800">{item.title}</span>
                {item.scheduled_date && (
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-500">
                    {item.scheduled_date}
                  </span>
                )}
                <span className="rounded bg-indigo-50 px-2 py-0.5 text-xs text-indigo-600">
                  {item.status === 'adopted'
                    ? '已采纳'
                    : item.status === 'skipped'
                      ? '已跳过'
                      : '待处理'}
                </span>
              </div>
              <p className="mt-1 text-sm text-slate-600">{item.reason}</p>
              {data && (
                <div className="mt-2 flex gap-2">
                  <Button
                    variant="ghost"
                    className="px-2 py-1 text-xs"
                    disabled={item.status !== 'active'}
                    onClick={() => act(data.id, item.task_id, 'adopt')}
                  >
                    采纳（转到今天）
                  </Button>
                  <Button
                    variant="danger"
                    className="px-2 py-1 text-xs"
                    disabled={item.status !== 'active'}
                    onClick={() => act(data.id, item.task_id, 'skip')}
                  >
                    跳过
                  </Button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}
