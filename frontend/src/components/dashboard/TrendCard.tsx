import { Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { Card, Empty, SectionTitle } from '../ui'
import type { TrendPoint } from '../../types'

const ACCENT = '#f97316'
const REGULAR = '#fdba74'
const GRID = '#ece9e2'
const AXIS = '#9a968c'

const WEEKDAYS = ['日', '一', '二', '三', '四', '五', '六']

function weekdayLabel(dateStr: string): string {
  const [y, m, d] = dateStr.split('-').map(Number)
  const day = new Date(y, (m ?? 1) - 1, d ?? 1).getDay()
  return `周${WEEKDAYS[day]}`
}

const tooltipStyle = {
  borderRadius: 8,
  border: '1px solid #ece9e2',
  fontSize: 12,
  color: '#0b0b0b',
}

export function TrendCard({ trend }: { trend: TrendPoint[] }) {
  const isEmpty = trend.length === 0 || trend.every((point) => point.minutes === 0)
  const lastIndex = trend.length - 1

  return (
    <Card>
      <SectionTitle
        action={<span className="text-xs text-slate-400">分钟 / 天</span>}
      >
        本周学习趋势
      </SectionTitle>

      {isEmpty ? (
        <Empty>近 7 天暂无学习时长记录。</Empty>
      ) : (
        <div className="h-48">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={trend} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke={GRID} />
              <XAxis
                dataKey="date"
                tickFormatter={weekdayLabel}
                tick={{ fill: AXIS, fontSize: 12 }}
                axisLine={false}
                tickLine={false}
              />
              <YAxis
                allowDecimals={false}
                tick={{ fill: AXIS, fontSize: 12 }}
                axisLine={false}
                tickLine={false}
                width={40}
              />
              <Tooltip
                contentStyle={tooltipStyle}
                cursor={{ fill: 'rgba(249,115,22,0.06)' }}
                labelFormatter={(value) => String(value)}
              />
              <Bar dataKey="minutes" name="学习时长" radius={[6, 6, 0, 0]} maxBarSize={28}>
                {trend.map((point, index) => (
                  <Cell key={point.date} fill={index === lastIndex ? ACCENT : REGULAR} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  )
}
