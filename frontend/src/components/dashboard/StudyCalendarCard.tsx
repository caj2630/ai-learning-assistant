import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api'
import type { StudyLog } from '../../types'
import { Card, SectionTitle } from '../ui'

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']

function pad(n: number): string {
  return String(n).padStart(2, '0')
}

function monthRange(year: number, month: number): { from: string; to: string; days: number } {
  const days = new Date(year, month, 0).getDate()
  return {
    from: `${year}-${pad(month)}-01`,
    to: `${year}-${pad(month)}-${pad(days)}`,
    days,
  }
}

export function StudyCalendarCard({ today }: { today: string | null }) {
  const [cursor, setCursor] = useState(() => {
    const base = today ?? new Date().toISOString().slice(0, 10)
    const [y, m] = base.split('-').map(Number)
    return { year: y, month: m }
  })
  const { year, month } = cursor

  const { from, to, days } = monthRange(year, month)

  // 打卡记录查询失败时 query.data 为 undefined，日历仍渲染网格但不标记任何日期。
  const logsQuery = useQuery({
    queryKey: ['logs', from, to],
    queryFn: () => api<StudyLog[]>(`/api/logs?from=${from}&to=${to}`),
  })

  const checkedDates = new Set(
    (logsQuery.data ?? []).filter((log) => log.completed).map((log) => log.log_date),
  )

  // 周一为首列：getDay() 中 0=周日，映射为 6。
  const firstWeekday = (new Date(year, month - 1, 1).getDay() + 6) % 7
  const cells: (number | null)[] = [
    ...Array.from({ length: firstWeekday }, () => null),
    ...Array.from({ length: days }, (_, i) => i + 1),
  ]

  function shiftMonth(delta: number) {
    const next = new Date(year, month - 1 + delta, 1)
    setCursor({ year: next.getFullYear(), month: next.getMonth() + 1 })
  }

  return (
    <Card>
      <SectionTitle
        action={
          <div className="flex items-center gap-1 text-slate-400">
            <button
              type="button"
              onClick={() => shiftMonth(-1)}
              aria-label="上个月"
              className="rounded px-1.5 py-0.5 hover:bg-slate-100"
            >
              ‹
            </button>
            <span className="text-xs text-slate-600">
              {year} 年 {month} 月
            </span>
            <button
              type="button"
              onClick={() => shiftMonth(1)}
              aria-label="下个月"
              className="rounded px-1.5 py-0.5 hover:bg-slate-100"
            >
              ›
            </button>
          </div>
        }
      >
        学习日历
      </SectionTitle>

      <div className="grid grid-cols-7 gap-1 text-center text-[11px] text-slate-400">
        {WEEKDAYS.map((label) => (
          <span key={label}>{label}</span>
        ))}
      </div>

      <div className="mt-1 grid grid-cols-7 gap-1 text-center text-xs">
        {cells.map((day, index) => {
          if (day === null) return <span key={`pad-${index}`} />
          const dateStr = `${year}-${pad(month)}-${pad(day)}`
          const isToday = dateStr === today
          const checked = checkedDates.has(dateStr)
          return (
            <span
              key={dateStr}
              className={`flex h-7 items-center justify-center rounded-lg tabular-nums ${
                isToday
                  ? 'bg-accent font-medium text-white'
                  : checked
                    ? 'bg-accent-soft text-accent'
                    : 'text-slate-600'
              }`}
              title={checked ? `${dateStr} 已打卡` : dateStr}
            >
              {day}
            </span>
          )
        })}
      </div>
    </Card>
  )
}
