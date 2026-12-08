import { useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import type { Settings } from '../types'
import { Button, Card, ErrorText, Field, Input, Loading, SectionTitle } from '../components/ui'

const TIMEZONES = [
  'Asia/Shanghai',
  'Asia/Hong_Kong',
  'Asia/Tokyo',
  'Asia/Singapore',
  'Europe/London',
  'America/New_York',
  'America/Los_Angeles',
  'Australia/Sydney',
]

function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('zh-CN')
}

export function SettingsPage() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()

  const settingsQuery = useQuery({
    queryKey: ['settings'],
    queryFn: () => api<Settings>('/api/settings'),
  })

  function leaveSession() {
    queryClient.setQueryData(['me'], null)
    queryClient.removeQueries({ predicate: (query) => query.queryKey[0] !== 'me' })
    navigate('/login', { replace: true })
  }

  if (settingsQuery.isLoading) return <Loading />

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">设置</h1>
        <p className="text-xs text-slate-500">账号信息、学习提醒与安全选项。</p>
      </div>

      <ErrorText error={settingsQuery.error} />

      {settingsQuery.data && (
        <>
          <AccountCard settings={settingsQuery.data} />
          <ReminderCard settings={settingsQuery.data} />
          <PasswordCard />
          <SessionCard onDone={leaveSession} />
          <DangerCard onDone={leaveSession} />
        </>
      )}
    </div>
  )
}

function AccountCard({ settings }: { settings: Settings }) {
  const queryClient = useQueryClient()
  const [timezone, setTimezone] = useState(settings.timezone)
  const [saved, setSaved] = useState(false)

  const mutation = useMutation({
    mutationFn: (value: string) =>
      api<Settings>('/api/settings', {
        method: 'PUT',
        body: JSON.stringify({ timezone: value }),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(['settings'], data)
      queryClient.invalidateQueries({ queryKey: ['me'] })
      queryClient.invalidateQueries({ queryKey: ['dashboard'] })
      setSaved(true)
    },
  })

  const options = TIMEZONES.includes(timezone) ? TIMEZONES : [timezone, ...TIMEZONES]

  return (
    <Card>
      <SectionTitle>账号信息</SectionTitle>
      <div className="space-y-3">
        <Field label="邮箱">
          <Input value={settings.email} disabled className="bg-slate-50 text-slate-500" />
        </Field>
        <Field label="注册时间">
          <Input
            value={formatDate(settings.created_at)}
            disabled
            className="bg-slate-50 text-slate-500"
          />
        </Field>
        <Field label="时区（影响「今天」的判定与连续打卡）">
          <select
            value={timezone}
            onChange={(event) => {
              setTimezone(event.target.value)
              setSaved(false)
            }}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent-border/60"
          >
            {options.map((item) => (
              <option key={item} value={item}>
                {item}
              </option>
            ))}
          </select>
        </Field>
        <div className="flex items-center gap-3">
          <Button
            disabled={mutation.isPending || timezone === settings.timezone}
            onClick={() => mutation.mutate(timezone)}
          >
            {mutation.isPending ? '保存中…' : '保存'}
          </Button>
          {saved && !mutation.isPending && <span className="text-xs text-emerald-600">已保存</span>}
        </div>
        <ErrorText error={mutation.error} />
      </div>
    </Card>
  )
}

function ReminderCard({ settings }: { settings: Settings }) {
  const queryClient = useQueryClient()
  const [enabled, setEnabled] = useState(settings.reminder_enabled)
  const [time, setTime] = useState(settings.reminder_time)
  const [saved, setSaved] = useState(false)

  const mutation = useMutation({
    mutationFn: (body: { reminder_enabled: boolean; reminder_time: string }) =>
      api<Settings>('/api/settings', { method: 'PUT', body: JSON.stringify(body) }),
    onSuccess: (data) => {
      queryClient.setQueryData(['settings'], data)
      setSaved(true)
    },
  })

  const dirty = enabled !== settings.reminder_enabled || time !== settings.reminder_time

  return (
    <Card>
      <SectionTitle>学习提醒</SectionTitle>
      <div className="space-y-3">
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input
            type="checkbox"
            checked={enabled}
            onChange={(event) => {
              setEnabled(event.target.checked)
              setSaved(false)
            }}
            className="h-4 w-4 accent-[var(--color-accent)]"
          />
          每天给我发邮件提醒
        </label>
        <Field label="提醒时间（按你的时区）">
          <Input
            type="time"
            value={time}
            onChange={(event) => {
              setTime(event.target.value)
              setSaved(false)
            }}
          />
        </Field>
        <p className="text-xs text-slate-500">
          只在当天还有未完成任务时发送，每天最多一封。
        </p>
        <div className="flex items-center gap-3">
          <Button
            disabled={mutation.isPending || !dirty}
            onClick={() => mutation.mutate({ reminder_enabled: enabled, reminder_time: time })}
          >
            {mutation.isPending ? '保存中…' : '保存'}
          </Button>
          {saved && !mutation.isPending && <span className="text-xs text-emerald-600">已保存</span>}
        </div>
        <ErrorText error={mutation.error} />
      </div>
    </Card>
  )
}

function PasswordCard() {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [localError, setLocalError] = useState<string | null>(null)
  const [done, setDone] = useState(false)

  const mutation = useMutation({
    mutationFn: (body: { current_password: string; new_password: string }) =>
      api('/api/auth/password/change', { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: () => {
      setCurrent('')
      setNext('')
      setConfirm('')
      setDone(true)
    },
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    setLocalError(null)
    setDone(false)
    if (next !== confirm) {
      setLocalError('两次输入的新密码不一致')
      return
    }
    mutation.mutate({ current_password: current, new_password: next })
  }

  return (
    <Card>
      <SectionTitle>修改密码</SectionTitle>
      <form className="space-y-3" onSubmit={submit}>
        <Field label="当前密码">
          <Input
            type="password"
            value={current}
            autoComplete="current-password"
            onChange={(event) => setCurrent(event.target.value)}
          />
        </Field>
        <Field label="新密码（至少 8 位，含字母和数字）">
          <Input
            type="password"
            value={next}
            autoComplete="new-password"
            onChange={(event) => setNext(event.target.value)}
          />
        </Field>
        <Field label="确认新密码">
          <Input
            type="password"
            value={confirm}
            autoComplete="new-password"
            onChange={(event) => setConfirm(event.target.value)}
          />
        </Field>
        {localError && <p className="text-sm text-red-600">{localError}</p>}
        <ErrorText error={mutation.error} />
        {done && <p className="text-xs text-emerald-600">密码已修改，其他设备已退出登录。</p>}
        <Button
          type="submit"
          disabled={mutation.isPending || !current || !next || !confirm}
        >
          {mutation.isPending ? '提交中…' : '修改密码'}
        </Button>
      </form>
    </Card>
  )
}

function SessionCard({ onDone }: { onDone: () => void }) {
  const mutation = useMutation({
    mutationFn: () => api('/api/auth/logout-all', { method: 'POST' }),
    onSuccess: onDone,
  })

  return (
    <Card>
      <SectionTitle>登录设备</SectionTitle>
      <p className="text-sm text-slate-600">
        在公共设备上登录过？退出所有设备后需要重新登录。
      </p>
      <ErrorText error={mutation.error} />
      <Button
        variant="ghost"
        className="mt-3"
        disabled={mutation.isPending}
        onClick={() => mutation.mutate()}
      >
        {mutation.isPending ? '处理中…' : '退出所有设备'}
      </Button>
    </Card>
  )
}

function DangerCard({ onDone }: { onDone: () => void }) {
  const [open, setOpen] = useState(false)
  const [password, setPassword] = useState('')

  const mutation = useMutation({
    mutationFn: (value: string) =>
      api('/api/auth/me', { method: 'DELETE', body: JSON.stringify({ password: value }) }),
    onSuccess: onDone,
  })

  return (
    <Card className="border-red-200/80">
      <SectionTitle>删除账号</SectionTitle>
      <p className="text-sm text-slate-600">
        会一并删除你的考试、计划、打卡记录与对话记录，且无法恢复。
      </p>
      <ErrorText error={mutation.error} />

      {!open ? (
        <Button variant="danger" className="mt-3" onClick={() => setOpen(true)}>
          删除账号…
        </Button>
      ) : (
        <div className="mt-3 space-y-3">
          <Field label="输入登录密码以确认">
            <Input
              type="password"
              value={password}
              autoComplete="current-password"
              onChange={(event) => setPassword(event.target.value)}
            />
          </Field>
          <div className="flex gap-2">
            <Button
              variant="danger"
              disabled={mutation.isPending || password === ''}
              onClick={() => mutation.mutate(password)}
            >
              {mutation.isPending ? '删除中…' : '确认删除'}
            </Button>
            <Button
              variant="ghost"
              disabled={mutation.isPending}
              onClick={() => {
                setOpen(false)
                setPassword('')
              }}
            >
              取消
            </Button>
          </div>
        </div>
      )}
    </Card>
  )
}
