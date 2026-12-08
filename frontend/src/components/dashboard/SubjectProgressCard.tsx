import { Card, Empty, SectionTitle } from '../ui'
import type { SubjectProgress } from '../../types'

export function SubjectProgressCard({ subjects }: { subjects: SubjectProgress[] }) {
  return (
    <Card>
      <SectionTitle>各科目进度</SectionTitle>

      {subjects.length === 0 ? (
        <Empty>还没有科目进度：先在「学习计划」里建立科目与任务。</Empty>
      ) : (
        <ul className="space-y-3">
          {subjects.map((subject) => {
            const percent = Math.round(Math.min(1, Math.max(0, subject.progress)) * 100)
            return (
              <li key={subject.subject_id}>
                <div className="flex items-baseline justify-between gap-2 text-sm">
                  <span className="truncate font-medium text-slate-800">{subject.name}</span>
                  <span className="shrink-0 tabular-nums text-xs text-slate-500">
                    {subject.completed}/{subject.total} · {percent}%
                  </span>
                </div>
                <div
                  role="progressbar"
                  aria-valuenow={percent}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-label={`${subject.name} 完成进度`}
                  className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-slate-100"
                >
                  <div
                    className="h-full rounded-full bg-accent transition-[width] duration-300"
                    style={{ width: `${percent}%` }}
                  />
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
