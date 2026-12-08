import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { api } from '../../api'
import type { Settings } from '../../types'
import { Card, SectionTitle } from '../ui'

export function RemindersCard() {
  const settingsQuery = useQuery({
    queryKey: ['settings'],
    queryFn: () => api<Settings>('/api/settings'),
  })

  const settings = settingsQuery.data
  const enabled = settings?.reminder_enabled ?? false

  return (
    <Card>
      <SectionTitle
        action={
          <Link to="/settings" className="text-xs text-accent hover:underline">
            去设置 →
          </Link>
        }
      >
        学习提醒
      </SectionTitle>

      {!settings && <p className="text-sm text-slate-400">加载中…</p>}

      {settings && enabled && (
        <p className="text-sm text-slate-600">
          每天 <span className="font-medium text-slate-800">{settings.reminder_time}</span>{' '}
          邮件提醒你完成当天任务。
        </p>
      )}

      {settings && !enabled && (
        <p className="text-sm text-slate-500">
          还没开启。到设置里定个时间，每天给你发一封待办提醒邮件。
        </p>
      )}
    </Card>
  )
}
