import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import type { Exam, ExamDetail, Plan, PlanDraft, PlanTask } from '../types'
import { Button, Card, Empty, ErrorText, Field, Input, Loading, SectionTitle } from '../components/ui'

export function PlanPage() {
  const queryClient = useQueryClient()
  const [examId, setExamId] = useState<number | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  const examsQuery = useQuery({
    queryKey: ['exams'],
    queryFn: () => api<Exam[]>('/api/exams'),
  })

  useEffect(() => {
    if (examId === null && examsQuery.data && examsQuery.data.length > 0) {
      setExamId(examsQuery.data[0].id)
    }
  }, [examsQuery.data, examId])

  const detailQuery = useQuery({
    queryKey: ['exam', examId],
    queryFn: () => api<ExamDetail>(`/api/exams/${examId}`),
    enabled: examId !== null,
  })

  const planQuery = useQuery({
    queryKey: ['plan', examId],
    queryFn: () => api<Plan>(`/api/exams/${examId}/plan`),
    enabled: examId !== null,
  })

  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError(null)
    try {
      await action()
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  async function refreshPlan() {
    await queryClient.invalidateQueries({ queryKey: ['plan', examId] })
    await queryClient.invalidateQueries({ queryKey: ['exam', examId] })
  }

  const exam = detailQuery.data
  const tasks = planQuery.data?.tasks ?? []

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">学习计划</h1>
      </div>

      <CreateExamCard
        onCreated={(created) => {
          setExamId(created.id)
          queryClient.invalidateQueries({ queryKey: ['exams'] })
        }}
      />

      {(examsQuery.data?.length ?? 0) > 0 && (
        <div className="flex flex-wrap gap-2">
          {examsQuery.data!.map((item) => (
            <button
              key={item.id}
              onClick={() => setExamId(item.id)}
              className={`rounded-lg border px-3 py-1.5 text-sm ${
                item.id === examId
                  ? 'border-indigo-300 bg-indigo-50 text-indigo-700'
                  : 'border-slate-200 bg-white text-slate-600'
              }`}
            >
              {item.name} · {item.exam_date}
            </button>
          ))}
        </div>
      )}

      <ErrorText error={error} />

      {examsQuery.isLoading && <Loading />}
      {examsQuery.data && examsQuery.data.length === 0 && <Empty>还没有考试，先创建一场考试。</Empty>}

      {exam && (
        <div className="grid gap-5 lg:grid-cols-2">
          <Card>
            <SectionTitle>科目与章节</SectionTitle>
            <SubjectsEditor exam={exam} onChange={refreshPlan} />
          </Card>

          <Card>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <SectionTitle>计划任务</SectionTitle>
              <div className="flex gap-2">
                <Button
                  variant="ghost"
                  disabled={busy || !examId}
                  onClick={() =>
                    run(async () => {
                      if (!examId) return
                      const generated = await api<{ draft: PlanDraft }>(
                        `/api/exams/${examId}/plan/generate`,
                        { method: 'POST' },
                      )
                      const ok = window.confirm(
                        `将生成 ${generated.draft.subjects.length} 个科目、${generated.draft.tasks.length} 个任务，并替换现有任务。确认？`,
                      )
                      if (!ok) return
                      await api(`/api/exams/${examId}/plan/apply?replace=true`, {
                        method: 'POST',
                        body: JSON.stringify(generated.draft),
                      })
                      await refreshPlan()
                    })
                  }
                >
                  生成计划
                </Button>
                <Button
                  variant="ghost"
                  disabled={busy || !examId}
                  onClick={() =>
                    run(async () => {
                      if (!examId) return
                      const preview = await api<{
                        changes: { task_id: number; scheduled_date: string }[]
                      }>(`/api/exams/${examId}/plan/reschedule`, { method: 'POST' })
                      if (preview.changes.length === 0) {
                        window.alert('没有需要重排的未完成任务')
                        return
                      }
                      const ok = window.confirm(
                        `将重排 ${preview.changes.length} 个未完成任务，已完成任务保持不变。确认？`,
                      )
                      if (!ok) return
                      await api(`/api/exams/${examId}/plan/reschedule?confirm=true`, {
                        method: 'POST',
                      })
                      await refreshPlan()
                    })
                  }
                >
                  重新排期
                </Button>
              </div>
            </div>

            <AddTaskForm exam={exam} onCreated={refreshPlan} />

            {planQuery.isLoading && <Loading />}
            {tasks.length === 0 ? (
              <Empty>还没有计划任务，可以点击「生成计划」或手工添加。</Empty>
            ) : (
              <ul className="mt-3 space-y-2">
                {tasks.map((task) => (
                  <TaskRow key={task.id} task={task} onChange={refreshPlan} />
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
    </div>
  )
}

function CreateExamCard({ onCreated }: { onCreated: (exam: Exam) => void }) {
  const [name, setName] = useState('')
  const [examDate, setExamDate] = useState('')
  const [dailyMinutes, setDailyMinutes] = useState('60')
  const [error, setError] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const created = await api<Exam>('/api/exams', {
        method: 'POST',
        body: JSON.stringify({
          name,
          exam_date: examDate,
          daily_minutes: Number(dailyMinutes),
        }),
      })
      setName('')
      setExamDate('')
      onCreated(created)
    } catch (err) {
      setError(err)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <SectionTitle>创建考试</SectionTitle>
      <form className="grid gap-3 sm:grid-cols-4 sm:items-end" onSubmit={onSubmit}>
        <Field label="考试名称">
          <Input required value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="考试日期">
          <Input
            type="date"
            required
            value={examDate}
            onChange={(e) => setExamDate(e.target.value)}
          />
        </Field>
        <Field label="每日分钟">
          <Input
            type="number"
            min={1}
            max={1440}
            required
            value={dailyMinutes}
            onChange={(e) => setDailyMinutes(e.target.value)}
          />
        </Field>
        <Button type="submit" disabled={busy}>
          创建
        </Button>
        <div className="sm:col-span-4">
          <ErrorText error={error} />
        </div>
      </form>
    </Card>
  )
}

function SubjectsEditor({ exam, onChange }: { exam: ExamDetail; onChange: () => Promise<void> }) {
  const [subjectName, setSubjectName] = useState('')
  const [error, setError] = useState<unknown>(null)

  async function addSubject(event: FormEvent) {
    event.preventDefault()
    if (!subjectName.trim()) return
    setError(null)
    try {
      await api(`/api/exams/${exam.id}/subjects`, {
        method: 'POST',
        body: JSON.stringify({ name: subjectName.trim() }),
      })
      setSubjectName('')
      await onChange()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <div className="space-y-3">
      {exam.subjects.length === 0 && <Empty>还没有科目，添加一个开始建立结构。</Empty>}
      {exam.subjects.map((subject) => (
        <div key={subject.id} className="rounded-lg border border-slate-200 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-slate-800">{subject.name}</span>
          </div>
          <div className="mt-2 flex flex-wrap gap-1">
            {subject.chapters.map((chapter) => (
              <span
                key={chapter.id}
                className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600"
              >
                {chapter.name}
              </span>
            ))}
          </div>
          <AddChapterForm subjectId={subject.id} onCreated={onChange} />
        </div>
      ))}
      <form className="flex gap-2" onSubmit={addSubject}>
        <Input
          placeholder="新增科目"
          value={subjectName}
          onChange={(e) => setSubjectName(e.target.value)}
        />
        <Button type="submit" variant="ghost">
          添加
        </Button>
      </form>
      <ErrorText error={error} />
    </div>
  )
}

function AddChapterForm({
  subjectId,
  onCreated,
}: {
  subjectId: number
  onCreated: () => Promise<void>
}) {
  const [name, setName] = useState('')
  const [error, setError] = useState<unknown>(null)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!name.trim()) return
    setError(null)
    try {
      await api(`/api/subjects/${subjectId}/chapters`, {
        method: 'POST',
        body: JSON.stringify({ name: name.trim() }),
      })
      setName('')
      await onCreated()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <form className="mt-2 flex gap-2" onSubmit={onSubmit}>
      <Input
        placeholder="新增章节"
        value={name}
        onChange={(e) => setName(e.target.value)}
        className="text-xs"
      />
      <Button type="submit" variant="ghost" className="px-2 py-1 text-xs">
        添加
      </Button>
      <ErrorText error={error} />
    </form>
  )
}

function AddTaskForm({
  exam,
  onCreated,
}: {
  exam: ExamDetail
  onCreated: () => Promise<void>
}) {
  const [title, setTitle] = useState('')
  const [scheduledDate, setScheduledDate] = useState(new Date().toISOString().slice(0, 10))
  const [estMinutes, setEstMinutes] = useState('30')
  const [error, setError] = useState<unknown>(null)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!title.trim()) return
    setError(null)
    try {
      await api(`/api/exams/${exam.id}/plan/tasks`, {
        method: 'POST',
        body: JSON.stringify({
          scheduled_date: scheduledDate,
          title: title.trim(),
          est_minutes: Number(estMinutes),
        }),
      })
      setTitle('')
      await onCreated()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <form className="grid gap-2 sm:grid-cols-4" onSubmit={onSubmit}>
      <Input placeholder="任务标题" value={title} onChange={(e) => setTitle(e.target.value)} />
      <Input
        type="date"
        value={scheduledDate}
        onChange={(e) => setScheduledDate(e.target.value)}
      />
      <Input
        type="number"
        min={1}
        max={1440}
        value={estMinutes}
        onChange={(e) => setEstMinutes(e.target.value)}
      />
      <Button type="submit" variant="ghost">
        添加任务
      </Button>
      <div className="sm:col-span-4">
        <ErrorText error={error} />
      </div>
    </form>
  )
}

function TaskRow({ task, onChange }: { task: PlanTask; onChange: () => Promise<void> }) {
  const [title, setTitle] = useState(task.title)
  const [error, setError] = useState<unknown>(null)

  async function save() {
    setError(null)
    try {
      await api(`/api/plan/tasks/${task.id}`, {
        method: 'PUT',
        body: JSON.stringify({ title }),
      })
      await onChange()
    } catch (err) {
      setError(err)
    }
  }

  async function remove() {
    if (!window.confirm('删除该任务？')) return
    setError(null)
    try {
      await api(`/api/plan/tasks/${task.id}`, { method: 'DELETE' })
      await onChange()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <li className="rounded-lg border border-slate-200 p-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-500">
          {task.scheduled_date}
        </span>
        <span className="rounded bg-indigo-50 px-2 py-0.5 text-xs text-indigo-600">
          {task.phase}
        </span>
        <span className={task.status === 'done' ? 'text-slate-400 line-through' : 'text-slate-800'}>
          {task.title}
        </span>
        <span className="text-xs text-slate-400">{task.est_minutes} 分钟</span>
        <div className="ml-auto flex gap-1">
          <Button variant="ghost" className="px-2 py-1 text-xs" onClick={save}>
            保存
          </Button>
          <Button variant="danger" className="px-2 py-1 text-xs" onClick={remove}>
            删除
          </Button>
        </div>
      </div>
      <div className="mt-2 flex gap-2">
        <Input value={title} onChange={(e) => setTitle(e.target.value)} className="text-xs" />
      </div>
      <ErrorText error={error} />
    </li>
  )
}
