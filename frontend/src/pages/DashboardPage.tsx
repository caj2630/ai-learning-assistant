import { useQuery } from '@tanstack/react-query'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { api } from '../api'
import type { Dashboard, TrendPoint } from '../types'
import { Card, Empty, ErrorText, Loading, SectionTitle } from '../components/ui'

const SERIES = '#2a78d6'
const GRID = '#e1e0d9'
const AXIS = '#898781'
const AXIS_LINE = '#c3c2b7'

const tooltipStyle = {
  borderRadius: 8,
  border: '1px solid #e1e0d9',
  fontSize: 12,
  color: '#0b0b0b',
}

function formatDay(value: string) {
  return value.slice(5)
}

export function DashboardPage() {
  const dashboardQuery = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<Dashboard>('/api/dashboard/summary'),
  })

  if (dashboardQuery.isLoading) return <Loading />
  const error = dashboardQuery.error
  const data = dashboardQuery.data

  return (
    <div className="space-y-5">
      <h1 className="text-xl font-semibold text-slate-900">Dashboard</h1>
      <ErrorText error={error} />

      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <StatTile label="连续打卡" value={`${data.streak_days}`} unit="天" />
            <StatTile label="今日完成" value={`${data.today.completed}/${data.today.total}`} />
            <StatTile label="累计时长" value={`${data.total_minutes}`} unit="分钟" />
            <StatTile label="本周时长" value={`${data.week_minutes}`} unit="分钟" />
            <StatTile label="计划完成率" value={`${Math.round(data.completion_rate * 100)}`} unit="%" />
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <SectionTitle>近 7 天学习时长（分钟）</SectionTitle>
              {data.trend.every((point) => point.minutes === 0) ? (
                <Empty>近 7 天暂无学习时长记录。</Empty>
              ) : (
                <div className="h-48">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={data.trend} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                      <defs>
                        <linearGradient id="minutesFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor={SERIES} stopOpacity={0.18} />
                          <stop offset="100%" stopColor={SERIES} stopOpacity={0} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid vertical={false} stroke={GRID} />
                      <XAxis
                        dataKey="date"
                        tickFormatter={formatDay}
                        tick={{ fill: AXIS, fontSize: 12 }}
                        axisLine={{ stroke: AXIS_LINE }}
                        tickLine={false}
                      />
                      <YAxis
                        allowDecimals={false}
                        tick={{ fill: AXIS, fontSize: 12 }}
                        axisLine={false}
                        tickLine={false}
                        width={36}
                      />
                      <Tooltip contentStyle={tooltipStyle} />
                      <Area
                        type="monotone"
                        dataKey="minutes"
                        name="学习时长"
                        stroke={SERIES}
                        strokeWidth={2}
                        fill="url(#minutesFill)"
                        dot={{ r: 4, fill: SERIES }}
                        activeDot={{ r: 6 }}
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>

            <Card>
              <SectionTitle>近 7 天完成任务数</SectionTitle>
              {data.trend.every((point) => point.completed === 0) ? (
                <Empty>近 7 天暂无完成记录。</Empty>
              ) : (
                <div className="h-48">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={data.trend} margin={{ top: 8, right: 8, left: -18, bottom: 0 }} barCategoryGap={6}>
                      <CartesianGrid vertical={false} stroke={GRID} />
                      <XAxis
                        dataKey="date"
                        tickFormatter={formatDay}
                        tick={{ fill: AXIS, fontSize: 12 }}
                        axisLine={{ stroke: AXIS_LINE }}
                        tickLine={false}
                      />
                      <YAxis
                        allowDecimals={false}
                        tick={{ fill: AXIS, fontSize: 12 }}
                        axisLine={false}
                        tickLine={false}
                        width={36}
                      />
                      <Tooltip contentStyle={tooltipStyle} cursor={{ fill: 'rgba(42,120,214,0.06)' }} />
                      <Bar dataKey="completed" name="完成任务" fill={SERIES} radius={[4, 4, 0, 0]} maxBarSize={28} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </Card>
          </div>

          <Card>
            <SectionTitle>各科目进度</SectionTitle>
            {data.subjects.length === 0 ? (
              <Empty>还没有科目，去「学习计划」创建考试与科目。</Empty>
            ) : (
              <div className="space-y-3">
                {data.subjects.map((subject) => {
                  const percent = Math.round(subject.progress * 100)
                  return (
                    <div key={subject.subject_id} className="space-y-1">
                      <div className="flex items-center justify-between text-sm">
                        <span className="text-slate-700">{subject.name}</span>
                        <span className="text-slate-500">
                          {subject.completed}/{subject.total} · {percent}%
                        </span>
                      </div>
                      <div className="h-2 rounded-full bg-slate-100">
                        <div
                          className="h-2 rounded-full"
                          style={{ width: `${percent}%`, backgroundColor: SERIES }}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>
            )}
          </Card>

          <TrendTable trend={data.trend} />
        </>
      )}
    </div>
  )
}

function StatTile({ label, value, unit }: { label: string; value: string; unit?: string }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-2xl font-semibold text-slate-900">
        {value}
        {unit && <span className="ml-1 text-sm font-normal text-slate-500">{unit}</span>}
      </p>
    </div>
  )
}

function TrendTable({ trend }: { trend: TrendPoint[] }) {
  return (
    <details className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <summary className="cursor-pointer text-sm text-slate-500">查看数据表</summary>
      <table className="mt-3 w-full text-left text-xs tabular-nums">
        <thead className="text-slate-500">
          <tr>
            <th className="py-1 font-medium">日期</th>
            <th className="py-1 font-medium">学习时长（分钟）</th>
            <th className="py-1 font-medium">完成任务</th>
          </tr>
        </thead>
        <tbody className="text-slate-700">
          {trend.map((point) => (
            <tr key={point.date} className="border-t border-slate-100">
              <td className="py-1">{point.date}</td>
              <td className="py-1">{point.minutes}</td>
              <td className="py-1">{point.completed}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  )
}
