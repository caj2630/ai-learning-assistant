import { NavLink, Outlet, useNavigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { Sidebar } from './Sidebar'
import { Button } from './ui'

const mobileLinks = [
  { to: '/', label: '看板', end: true },
  { to: '/log', label: '记录' },
  { to: '/plan', label: '计划' },
  { to: '/recommendations', label: '推荐' },
  { to: '/chat', label: '对话' },
  { to: '/knowledge', label: '知识库' },
  { to: '/practice', label: '每日一练' },
  { to: '/settings', label: '设置' },
]

export function Layout() {
  const { logout } = useAuth()
  const navigate = useNavigate()

  async function handleLogout() {
    await logout()
    navigate('/login')
  }

  return (
    <div className="flex min-h-full bg-page">
      {/* 桌面端：左侧固定侧边栏 */}
      <aside className="hidden w-60 shrink-0 border-r border-slate-200/80 bg-white/60 lg:block">
        <div className="sticky top-0 h-screen overflow-y-auto">
          <Sidebar />
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* 窄屏：顶部导航条 */}
        <header className="border-b border-slate-200/80 bg-white lg:hidden">
          <div className="flex items-center gap-3 px-4 py-2.5">
            <span className="shrink-0 text-sm font-semibold text-slate-900">AI 学习助手</span>
            <nav className="flex min-w-0 flex-1 flex-wrap gap-1">
              {mobileLinks.map((link) => (
                <NavLink
                  key={link.to}
                  to={link.to}
                  end={link.end}
                  className={({ isActive }) =>
                    `rounded-lg px-2.5 py-1 text-sm ${
                      isActive ? 'bg-accent-soft font-medium text-accent' : 'text-slate-600'
                    }`
                  }
                >
                  {link.label}
                </NavLink>
              ))}
            </nav>
            <Button variant="ghost" className="shrink-0 px-2 py-1 text-xs" onClick={handleLogout}>
              登出
            </Button>
          </div>
        </header>

        <main className="min-w-0 flex-1 px-4 py-5 sm:px-6">
          <Outlet />
        </main>
      </div>
    </div>
  )
}
