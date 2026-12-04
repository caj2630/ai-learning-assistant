import { NavLink, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../api'
import { useAuth } from '../auth'
import type { Dashboard } from '../types'
import { Button } from './ui'

interface NavItem {
  to?: string
  label: string
  end?: boolean
  icon: string
}

const links: NavItem[] = [
  { to: '/', label: '学习看板', end: true, icon: '▦' },
  { to: '/log', label: '学习记录', icon: '✓' },
  { to: '/plan', label: '学习计划', icon: '☰' },
  { to: '/recommendations', label: '今日推荐', icon: '✦' },
  { label: 'AI 对话', icon: '💬' },
  { label: '设置', icon: '⚙' },
]

export function Sidebar() {
  const { user, logout } = useAuth()
  const navigate = useNavigate()

  // 与 Dashboard 共享缓存键，Dashboard 已加载时不再额外请求；失败时降级为 0，不阻塞导航。
  const dashboardQuery = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api<Dashboard>('/api/dashboard/summary'),
  })

  const email = user?.email ?? ''
  const displayName = email.split('@')[0] || '同学'
  const initial = (displayName[0] ?? 'U').toUpperCase()
  const streak = dashboardQuery.data?.streak_days ?? 0

  async function handleLogout() {
    await logout()
    navigate('/login')
  }

  return (
    <div className="flex h-full flex-col gap-4 p-4">
      <div className="rounded-2xl border border-slate-200/80 bg-white p-4 text-center shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
        <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-lg font-semibold text-accent">
          {initial}
        </div>
        <p className="mt-2 truncate text-sm font-medium text-slate-900">{displayName}</p>
        <p className="mt-1 text-xs text-slate-500">连续打卡 {streak} 天 🔥</p>
      </div>

      <nav className="flex-1 space-y-1">
        {links.map((link) =>
          link.to ? (
            <NavLink
              key={link.label}
              to={link.to}
              end={link.end}
              className={({ isActive }) =>
                `flex items-center gap-2.5 rounded-xl px-3 py-2 text-sm transition ${
                  isActive
                    ? 'bg-accent-soft font-medium text-accent'
                    : 'text-slate-600 hover:bg-slate-100'
                }`
              }
            >
              <span aria-hidden className="w-4 text-center text-xs">
                {link.icon}
              </span>
              {link.label}
            </NavLink>
          ) : (
            <span
              key={link.label}
              aria-disabled="true"
              title="即将上线"
              className="flex cursor-not-allowed items-center gap-2.5 rounded-xl px-3 py-2 text-sm text-slate-300"
            >
              <span aria-hidden className="w-4 text-center text-xs">
                {link.icon}
              </span>
              {link.label}
              <span className="ml-auto text-[10px] text-slate-300">即将上线</span>
            </span>
          ),
        )}
      </nav>

      <div className="border-t border-slate-200/80 pt-3">
        <p className="mb-2 truncate text-xs text-slate-400" title={email}>
          {email}
        </p>
        <Button variant="ghost" className="w-full" onClick={handleLogout}>
          登出
        </Button>
      </div>
    </div>
  )
}
