import { Card } from '../ui'
import type { TodayOverview, Weather } from '../../types'

function greetingByHour(): string {
  const hour = new Date().getHours()
  if (hour < 6) return '夜深了'
  if (hour < 12) return '早上好'
  if (hour < 14) return '中午好'
  if (hour < 18) return '下午好'
  return '晚上好'
}

// 后端返回 WMO 天气码映射后的图标标识，这里映射为 emoji，避免引入图标库。
const WEATHER_ICONS: Record<string, string> = {
  sunny: '☀️',
  'mostly-sunny': '🌤️',
  'partly-cloudy': '⛅',
  cloudy: '☁️',
  fog: '🌫️',
  drizzle: '🌦️',
  rain: '🌧️',
  showers: '🌦️',
  snow: '❄️',
  thunderstorm: '⛈️',
  unknown: '🌡️',
}

function WeatherBadge({ weather }: { weather?: Weather }) {
  // 加载中、失败或降级数据都渲染为轻量占位，不影响问候语与进度条。
  if (!weather || !weather.available || weather.temperature === null) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-slate-50 px-2.5 py-1 text-xs text-slate-400">
        🌡️ 天气暂不可用
      </span>
    )
  }

  const icon = WEATHER_ICONS[weather.icon] ?? WEATHER_ICONS.unknown
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-accent-soft px-2.5 py-1 text-xs text-slate-600">
      <span aria-hidden className="text-sm leading-none">{icon}</span>
      <span className="font-medium">{weather.city}</span>
      <span>{weather.temperature.toFixed(1)}°C</span>
      <span className="text-slate-500">{weather.description}</span>
    </span>
  )
}

export function GreetingCard({
  displayName,
  today,
  weather,
}: {
  displayName: string
  today?: TodayOverview
  weather?: Weather
}) {
  const total = today?.total ?? 0
  const completed = today?.completed ?? 0
  const percent = total > 0 ? Math.round((completed / total) * 100) : 0

  return (
    <Card className="flex h-full flex-col">
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <h1 className="text-xl font-semibold text-slate-900">
          {greetingByHour()}，{displayName} 👋
        </h1>
        <WeatherBadge weather={weather} />
      </div>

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
