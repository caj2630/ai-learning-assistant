import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import { useAuth } from '../auth'
import type { Exam, Plan, PlanTask, StudyLog } from '../types'
import { Button, Card, Empty, ErrorText, Field, Input, Loading, SectionTitle } from '../components/ui'

export function LogPage() {
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const timezone = user?.timezone ?? 'Asia/Shanghai'
  const today = new Date().toLocaleDateString('sv-SE', { timeZone: timezone })

  const [examId, setExamId] = useState<number | null>(null)
  const [from, setFrom] = useState(today)
  const [to, setTo] = useState(today)

  const examsQuery = useQuery({
    queryKey: ['exams'],
    queryFn: () => api<Exam[]>('/api/exams'),
  })

  useEffect(() => {
    if (examId === null && examsQuery.data && examsQuery.data.length > 0) {
      setExamId(examsQuery.data[0].id)
    }
  }, [examsQuery.data, examId])

  const planQuery = useQuery({
    queryKey: ['plan', examId],
    queryFn: () => api<Plan>(`/api/exams/${examId}/plan`),
    enabled: examId !== null,
  })

  const checkinQuery = useQuery({
    queryKey: ['checkin', today],
    queryFn: () => api<{ log_date: string; checked_in: boolean }>(
      `/api/logs/checkin?on=${today}`,
    ),
  })

  // 今日已有记录：用于回显时长/掌握度/备注
  const todayLogsQuery = useQuery({
    queryKey: ['logs', 'today', today],
    queryFn: () => api<StudyLog[]>(`/api/logs?from=${today}&to=${today}`),
  })

  const logsQuery = useQuery({
    queryKey: ['logs', 'range', from, to],
    queryFn: () => api<StudyLog[]>(`/api/logs?from=${from}&to=${to}`),
  })

  async function refresh() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['plan', examId] }),
      queryClient.invalidateQueries({ queryKey: ['checkin', today] }),
      queryClient.invalidateQueries({ queryKey: ['logs'] }),
      queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
    ])
  }

  const todayTasks = (planQuery.data?.tasks ?? []).filter(
    (task) => task.scheduled_date === today,
  )
  const todayLogs = todayLogsQuery.data ?? []

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold text-slate-900">打卡</h1>
        <span
          className={`rounded-full px-3 py-1 text-sm ${
            checkinQuery.data?.checked_in
              ? 'bg-emerald-50 text-emerald-700'
              : 'bg-slate-100 text-slate-600'
          }`}
        >
          {checkinQuery.data?.checked_in ? '今日已打卡' : '今日未打卡'}
        </span>
      </div>

      <div className="flex flex-wrap gap-2">
        {examsQuery.data?.map((exam) => (
          <button
            key={exam.id}
            onClick={() => setExamId(exam.id)}
            className={`rounded-lg border px-3 py-1.5 text-sm ${
              exam.id === examId
                ? 'border-accent-border bg-accent-soft text-accent'
                : 'border-slate-200 bg-white text-slate-600'
            }`}
          >
            {exam.name}
          </button>
        ))}
      </div>

      <Card>
        <SectionTitle>今日任务 · {today}</SectionTitle>
        {planQuery.isLoading && <Loading />}
        {!planQuery.isLoading && todayTasks.length === 0 && (
          <Empty>今天没有计划任务，可以去「学习计划」里添加或生成。</Empty>
        )}
        <ul className="space-y-2">
          {todayTasks.map((task) => {
            const log = todayLogs.find((item) => item.task_id === task.id) ?? null
            return (
              <TaskLogRow
                key={`${task.id}:${task.status}:${log?.id ?? 'none'}:${log?.duration_minutes ?? ''}:${log?.mastery ?? ''}:${log?.note ?? ''}`}
                task={task}
                log={log}
                onSaved={refresh}
              />
            )
          })}
        </ul>
      </Card>

      <Card>
        <SectionTitle>历史记录</SectionTitle>
        <form className="mb-3 flex flex-wrap items-end gap-2" onSubmit={(e) => e.preventDefault()}>
          <Field label="从">
            <Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} />
          </Field>
          <Field label="到">
            <Input type="date" value={to} onChange={(e) => setTo(e.target.value)} />
          </Field>
        </form>
        {logsQuery.isLoading && <Loading />}
        {logsQuery.data && logsQuery.data.length === 0 && <Empty>该区间暂无记录。</Empty>}
        <ul className="space-y-1 text-sm">
          {logsQuery.data?.map((log) => (
            <li
              key={log.id}
              className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-100 px-3 py-2"
            >
              <span className="text-slate-500">{log.log_date}</span>
              <span className={log.completed ? 'text-emerald-600' : 'text-slate-400'}>
                {log.completed ? '已打卡' : '未完成'}
              </span>
              <span className="font-medium text-slate-700">
                {log.task_title ?? '独立学习记录'}
              </span>
              {log.duration_minutes !== null && (
                <span className="text-slate-600">{log.duration_minutes} 分钟</span>
              )}
              {log.mastery !== null && (
                <span className="text-slate-600">掌握度 {log.mastery}/5</span>
              )}
              {log.note && <span className="text-slate-500">备注：{log.note}</span>}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  )
}

function TaskLogRow({
  task,
  log,
  onSaved,
}: {
  task: PlanTask
  log: StudyLog | null
  onSaved: () => Promise<void>
}) {
  const [duration, setDuration] = useState(log?.duration_minutes?.toString() ?? '')
  const [mastery, setMastery] = useState(log?.mastery?.toString() ?? '')
  const [note, setNote] = useState(log?.note ?? '')
  const [error, setError] = useState<unknown>(null)

  async function toggle(completed: boolean) {
    setError(null)
    try {
      await api('/api/logs', {
        method: 'POST',
        body: JSON.stringify({ task_id: task.id, completed }),
      })
      await onSaved()
    } catch (err) {
      setError(err)
    }
  }

  async function saveDetails(event: FormEvent) {
    event.preventDefault()
    setError(null)
    const body: Record<string, unknown> = { task_id: task.id }
    if (duration !== '') body.duration_minutes = Number(duration)
    if (mastery !== '') body.mastery = Number(mastery)
    if (note !== '') body.note = note
    try {
      await api('/api/logs', { method: 'POST', body: JSON.stringify(body) })
      await onSaved()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <li className="rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <input
          type="checkbox"
          checked={task.status === 'done'}
          onChange={(e) => toggle(e.target.checked)}
          className="h-4 w-4 accent-[var(--color-accent)]"
        />
        <span
          className={
            task.status === 'done' ? 'text-slate-400 line-through' : 'text-slate-800'
          }
        >
          {task.title}
        </span>
        <span className="text-xs text-slate-400">
          {task.phase} · {task.est_minutes} 分钟
        </span>
        {log && (log.duration_minutes !== null || log.mastery !== null || log.note) && (
          <span className="ml-auto text-xs text-emerald-600">已记录</span>
        )}
      </div>
      <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={saveDetails}>
        <Field label="学习时长(分钟)">
          <Input
            type="number"
            min={0}
            max={1440}
            value={duration}
            onChange={(e) => setDuration(e.target.value)}
            className="w-28"
          />
        </Field>
        <Field label="掌握度">
          <select
            value={mastery}
            onChange={(e) => setMastery(e.target.value)}
            className="rounded-lg border border-slate-300 px-2 py-2 text-sm"
          >
            <option value="">未评</option>
            {[1, 2, 3, 4, 5].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </Field>
        <Field label="备注">
          <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="可选" />
        </Field>
        <Button type="submit" variant="ghost">
          保存
        </Button>
      </form>
      <ErrorText error={error} />
    </li>
  )
}
