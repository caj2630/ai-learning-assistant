import { Link } from 'react-router-dom'
import { Card, Empty, SectionTitle } from '../ui'
import type { Exam } from '../../types'

function diffDays(from: string, to: string): number {
  const [fy, fm, fd] = from.split('-').map(Number)
  const [ty, tm, td] = to.split('-').map(Number)
  const a = Date.UTC(fy, (fm ?? 1) - 1, fd ?? 1)
  const b = Date.UTC(ty, (tm ?? 1) - 1, td ?? 1)
  return Math.round((b - a) / 86400000)
}

export function ExamGoalsCard({ exams, today }: { exams: Exam[]; today: string | null }) {
  return (
    <Card>
      <SectionTitle>学习目标</SectionTitle>

      {exams.length === 0 ? (
        <Empty>
          还没有考试，
          <Link to="/plan" className="text-accent underline">
            去创建
          </Link>
          。
        </Empty>
      ) : (
        <ul className="space-y-3">
          {exams.map((exam) => {
            const days = today ? diffDays(today, exam.exam_date) : null
            const expired = days !== null && days < 0
            return (
              <li key={exam.id} className="flex items-start gap-2.5">
                <span
                  aria-hidden
                  className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${
                    expired ? 'bg-slate-300' : 'bg-accent'
                  }`}
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium text-slate-800">{exam.name}</p>
                  <p className={`text-xs ${expired ? 'text-slate-400' : 'text-accent'}`}>
                    {days === null
                      ? exam.exam_date
                      : expired
                        ? `已结束 · ${exam.exam_date}`
                        : days === 0
                          ? '今天考试'
                          : `还有 ${days} 天`}
                  </p>
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </Card>
  )
}
