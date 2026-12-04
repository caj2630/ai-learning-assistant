import { Card } from '../ui'
import type { TodayOverview } from '../../types'

function greetingByHour(): string {
  const hour = new Date().getHours()
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
}

export function GreetingCard({ displayName, today }: { displayName: string; today?: TodayOverview }) {
  const total = today?.total ?? 0
  const completed = today?.completed ?? 0
  const percent = total > 0 ? Math.round((completed / total) * 100) : 0

  return (
    <Card className="flex h-full flex-col">
      <h1 className="text-xl font-semibold text-slate-900">
        {greetingByHour()}，{displayName} 👋
      </h1>

      <div className="mt-auto pt-5">
        <div className="flex items-center justify-between text-xs text-slate-500">
          <span>今日目标</span>
          <span>
            {total > 0 ? (
              <>
                已完成 {completed} / {total} · {percent}%
              </>
            ) : (
              '暂无目标'
            )}
          </span>
        </div>
        <div className="mt-2 h-2 rounded-full bg-slate-100">
          <div
            className="h-2 rounded-full bg-accent transition-all"
            style={{ width: `${percent}%` }}
          />
        </div>
        {total === 0 && (
          <p className="mt-2 text-xs text-slate-400">今天没有计划任务，去「学习计划」创建或生成计划。</p>
        )}
      </div>
    </Card>
  )
}
