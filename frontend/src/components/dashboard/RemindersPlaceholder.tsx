import { Card, PlaceholderBadge, SectionTitle } from '../ui'

const SAMPLE_REMINDERS = [
  { dot: 'bg-accent', text: '今日任务提醒' },
  { dot: 'bg-emerald-500', text: '未完成复习提醒' },
  { dot: 'bg-violet-500', text: '考试倒计时提醒' },
]

export function RemindersPlaceholder() {
  return (
    <Card>
      <SectionTitle action={<PlaceholderBadge />}>学习提醒</SectionTitle>

      <ul className="space-y-2.5">
        {SAMPLE_REMINDERS.map((item) => (
          <li key={item.text} className="flex items-center gap-2.5 text-sm text-slate-400">
            <span aria-hidden className={`h-2 w-2 shrink-0 rounded-full ${item.dot} opacity-50`} />
            {item.text}
          </li>
        ))}
      </ul>

      <p className="mt-3 text-xs text-slate-400">提醒规则尚未接入，上线后可自定义每日提醒时间。</p>
    </Card>
  )
}
