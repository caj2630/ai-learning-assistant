interface Metric {
  label: string
  value: string
  unit?: string
}

export function MetricTiles({
  weekMinutes,
  streakDays,
  totalCompleted,
  completionRate,
}: {
  weekMinutes: number
  streakDays: number
  totalCompleted: number
  completionRate: number
}) {
  const metrics: Metric[] = [
    { label: '本周时长', value: (weekMinutes / 60).toFixed(1), unit: 'h' },
    { label: '连续打卡', value: String(streakDays), unit: '天' },
    { label: '完成任务', value: String(totalCompleted), unit: '项' },
    { label: '完成率', value: String(Math.round(completionRate * 100)), unit: '%' },
  ]

  return (
    <div className="grid grid-cols-2 gap-3">
      {metrics.map((metric) => (
        <div
          key={metric.label}
          className="rounded-2xl border border-slate-200/80 bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)]"
        >
          <p className="text-2xl font-semibold tabular-nums text-slate-900">
            {metric.value}
            {metric.unit && (
              <span className="ml-1 text-xs font-normal text-slate-400">{metric.unit}</span>
            )}
          </p>
          <p className="mt-1 text-xs text-slate-500">{metric.label}</p>
        </div>
      ))}
    </div>
  )
}
