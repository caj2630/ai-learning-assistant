import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ApiError, api } from '../api'
import type { Exam, ExamDetail, Plan, PlanDraft, PlanTask, Subject } from '../types'
import { Button, Card, Empty, ErrorText, Field, Input, Loading, SectionTitle } from '../components/ui'

const PHASES = ['基础', '强化', '冲刺']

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
    await queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }

  async function refreshExams() {
    await queryClient.invalidateQueries({ queryKey: ['exams'] })
    await queryClient.invalidateQueries({ queryKey: ['dashboard'] })
  }

  const exam = detailQuery.data
  const planTasks = planQuery.data?.tasks
  const tasks = planTasks ?? []

  const grouped = useMemo(() => groupByPhase(planTasks ?? []), [planTasks])

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <h1 className="text-xl font-semibold text-slate-900">学习计划</h1>
      </div>

      <CreateExamCard
        onCreated={async (created) => {
          setExamId(created.id)
          await refreshExams()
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
                  ? 'border-accent-border bg-accent-soft text-accent'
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
      {examsQuery.data && examsQuery.data.length === 0 && (
        <Empty>还没有考试，先创建一场考试，再生成或手工编排计划。</Empty>
      )}

      {exam && (
        <>
          <ExamSummaryCard
            key={`${exam.id}:${exam.name}:${exam.exam_date}:${exam.daily_minutes}`}
            exam={exam}
            busy={busy}
            onSave={(payload) =>
              run(async () => {
                await api(`/api/exams/${exam.id}`, {
                  method: 'PUT',
                  body: JSON.stringify(payload),
                })
                await refreshExams()
                await queryClient.invalidateQueries({ queryKey: ['exam', exam.id] })
              })
            }
            onDelete={() =>
              run(async () => {
                const ok = window.confirm(
                  `删除「${exam.name}」？其下的科目、章节、计划任务与推荐都会一并删除，学习记录保留。`,
                )
                if (!ok) return
                await api(`/api/exams/${exam.id}`, { method: 'DELETE' })
                setExamId(null)
                await refreshExams()
              })
            }
          />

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
                <div className="mt-4 space-y-4">
                  {grouped.map(([phase, phaseTasks]) => (
                    <section key={phase}>
                      <h3 className="mb-2 flex items-center gap-2 text-sm font-medium text-slate-700">
                        <span className="rounded bg-accent-soft px-2 py-0.5 text-xs text-accent">
                          {phase}
                        </span>
                        <span className="text-xs text-slate-400">
                          {phaseTasks.filter((t) => t.status === 'done').length}/
                          {phaseTasks.length} 已完成
                        </span>
                      </h3>
                      <ul className="space-y-2">
                        {phaseTasks.map((task) => (
                          <TaskRow
                            key={`${task.id}:${task.title}:${task.scheduled_date}:${task.phase}:${task.est_minutes}:${task.subject_id}:${task.chapter_id}:${task.status}`}
                            task={task}
                            exam={exam}
                            onChange={refreshPlan}
                          />
                        ))}
                      </ul>
                    </section>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  )
}

/** 按阶段分组（基础 → 强化 → 冲刺 → 其他），组内按日期、position、id 排序。 */
function groupByPhase(tasks: PlanTask[]): [string, PlanTask[]][] {
  const buckets = new Map<string, PlanTask[]>()
  for (const task of tasks) {
    const list = buckets.get(task.phase) ?? []
    list.push(task)
    buckets.set(task.phase, list)
  }
  const order = (phase: string) => {
    const index = PHASES.indexOf(phase)
    return index === -1 ? PHASES.length : index
  }
  return [...buckets.entries()]
    .sort((a, b) => order(a[0]) - order(b[0]) || a[0].localeCompare(b[0]))
    .map(([phase, list]) => [
      phase,
      [...list].sort(
        (a, b) =>
          a.scheduled_date.localeCompare(b.scheduled_date) ||
          a.position - b.position ||
          a.id - b.id,
      ),
    ])
}

// ---------------------------------------------------------------------------
// 考试
// ---------------------------------------------------------------------------
function CreateExamCard({ onCreated }: { onCreated: (exam: Exam) => Promise<void> }) {
  const [name, setName] = useState('')
  const [examDate, setExamDate] = useState('')
  const [dailyMinutes, setDailyMinutes] = useState('60')
  const [subjects, setSubjects] = useState('')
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
      // 科目随考试一起创建，省掉一次往返
      const names = subjects
        .split(/[,，、\s]+/)
        .map((item) => item.trim())
        .filter(Boolean)
      for (const [index, subjectName] of names.entries()) {
        await api(`/api/exams/${created.id}/subjects`, {
          method: 'POST',
          body: JSON.stringify({ name: subjectName, position: index }),
        })
      }
      setName('')
      setExamDate('')
      setSubjects('')
      await onCreated(created)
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
          <Field label="科目（可留空，多个用逗号或空格分隔）">
            <Input
              placeholder="例如：听力 阅读 写作"
              value={subjects}
              onChange={(e) => setSubjects(e.target.value)}
            />
          </Field>
        </div>
        <div className="sm:col-span-4">
          <ErrorText error={error} />
        </div>
      </form>
    </Card>
  )
}

function ExamSummaryCard({
  exam,
  busy,
  onSave,
  onDelete,
}: {
  exam: ExamDetail
  busy: boolean
  onSave: (payload: { name: string; exam_date: string; daily_minutes: number }) => Promise<void>
  onDelete: () => Promise<void>
}) {
  const [editing, setEditing] = useState(false)
  const [name, setName] = useState(exam.name)
  const [examDate, setExamDate] = useState(exam.exam_date)
  const [dailyMinutes, setDailyMinutes] = useState(String(exam.daily_minutes))

  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">{exam.name}</h2>
          <p className="text-sm text-slate-500">
            考试日期 {exam.exam_date} · 每日 {exam.daily_minutes} 分钟 · {exam.subjects.length} 个科目
          </p>
        </div>
        <div className="flex gap-2">
          <Button variant="ghost" onClick={() => setEditing((value) => !value)}>
            {editing ? '取消' : '编辑'}
          </Button>
          <Button variant="danger" disabled={busy} onClick={onDelete}>
            删除考试
          </Button>
        </div>
      </div>

      {editing && (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-4 sm:items-end"
          onSubmit={(event) => {
            event.preventDefault()
            void onSave({
              name,
              exam_date: examDate,
              daily_minutes: Number(dailyMinutes),
            }).then(() => setEditing(false))
          }}
        >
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
            保存
          </Button>
          <p className="text-xs text-slate-500 sm:col-span-4">
            调整日期或每日时长后，可用「重新排期」把未完成任务重排到剩余天数内。
          </p>
        </form>
      )}
    </Card>
  )
}

// ---------------------------------------------------------------------------
// 科目与章节
// ---------------------------------------------------------------------------
function SubjectsEditor({
  exam,
  onChange,
}: {
  exam: ExamDetail
  onChange: () => Promise<void>
}) {
  const [subjectName, setSubjectName] = useState('')
  const [error, setError] = useState<unknown>(null)

  async function guard(action: () => Promise<void>) {
    setError(null)
    try {
      await action()
      await onChange()
    } catch (err) {
      setError(err)
    }
  }

  async function addSubject(event: FormEvent) {
    event.preventDefault()
    if (!subjectName.trim()) return
    await guard(async () => {
      await api(`/api/exams/${exam.id}/subjects`, {
        method: 'POST',
        body: JSON.stringify({ name: subjectName.trim(), position: exam.subjects.length }),
      })
      setSubjectName('')
    })
  }

  async function removeSubject(subject: Subject) {
    const ok = window.confirm(
      `删除科目「${subject.name}」？其下 ${subject.chapters.length} 个章节与引用这些章节的计划任务会一并删除。`,
    )
    if (!ok) return
    await guard(async () => {
      await api(`/api/subjects/${subject.id}`, { method: 'DELETE' })
    })
  }

  async function removeChapter(chapterId: number, chapterName: string) {
    await guard(async () => {
      try {
        await api(`/api/chapters/${chapterId}`, { method: 'DELETE' })
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          const ok = window.confirm(`${err.message}。确认删除「${chapterName}」？`)
          if (!ok) return
          await api(`/api/chapters/${chapterId}?confirm=true`, { method: 'DELETE' })
          return
        }
        throw err
      }
    })
  }

  return (
    <div className="space-y-3">
      {exam.subjects.length === 0 && <Empty>还没有科目，添加一个开始建立结构。</Empty>}
      {exam.subjects.map((subject) => (
        <div key={subject.id} className="rounded-lg border border-slate-200 p-3">
          <div className="flex flex-wrap items-center gap-2">
            <EditableName
              key={`subject-${subject.id}-${subject.name}`}
              value={subject.name}
              onSave={(next) =>
                guard(async () => {
                  await api(`/api/subjects/${subject.id}`, {
                    method: 'PUT',
                    body: JSON.stringify({ name: next, position: subject.position }),
                  })
                })
              }
            />
            <Button
              variant="danger"
              className="ml-auto px-2 py-1 text-xs"
              onClick={() => removeSubject(subject)}
            >
              删除科目
            </Button>
          </div>

          <ul className="mt-2 space-y-1">
            {subject.chapters.map((chapter) => (
              <li
                key={chapter.id}
                className="flex flex-wrap items-center gap-2 rounded bg-slate-50 px-2 py-1"
              >
                <EditableName
                  key={`chapter-${chapter.id}-${chapter.name}`}
                  value={chapter.name}
                  small
                  onSave={(next) =>
                    guard(async () => {
                      await api(`/api/chapters/${chapter.id}`, {
                        method: 'PUT',
                        body: JSON.stringify({ name: next, position: chapter.position }),
                      })
                    })
                  }
                />
                <Button
                  variant="danger"
                  className="ml-auto px-2 py-0.5 text-xs"
                  onClick={() => removeChapter(chapter.id, chapter.name)}
                >
                  删除
                </Button>
              </li>
            ))}
          </ul>

          <AddChapterForm
            subjectId={subject.id}
            position={subject.chapters.length}
            onCreated={onChange}
          />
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

function EditableName({
  value,
  onSave,
  small = false,
}: {
  value: string
  onSave: (next: string) => Promise<void>
  small?: boolean
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)

  if (!editing) {
    return (
      <button
        type="button"
        onClick={() => setEditing(true)}
        title="点击改名"
        className={`text-left ${
          small ? 'text-xs text-slate-600' : 'font-medium text-slate-800'
        } hover:text-accent`}
      >
        {value}
      </button>
    )
  }

  return (
    <span className="flex items-center gap-1">
      <Input
        autoFocus
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        className={small ? 'w-40 px-2 py-1 text-xs' : 'w-48 px-2 py-1 text-sm'}
      />
      <Button
        variant="ghost"
        className="px-2 py-1 text-xs"
        onClick={() => {
          const next = draft.trim()
          if (!next || next === value) {
            setEditing(false)
            setDraft(value)
            return
          }
          void onSave(next).then(() => setEditing(false))
        }}
      >
        保存
      </Button>
      <Button
        variant="ghost"
        className="px-2 py-1 text-xs"
        onClick={() => {
          setEditing(false)
          setDraft(value)
        }}
      >
        取消
      </Button>
    </span>
  )
}

function AddChapterForm({
  subjectId,
  position,
  onCreated,
}: {
  subjectId: number
  position: number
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
        body: JSON.stringify({ name: name.trim(), position }),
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

// ---------------------------------------------------------------------------
// 计划任务
// ---------------------------------------------------------------------------
function AddTaskForm({
  exam,
  onCreated,
}: {
  exam: ExamDetail
  onCreated: () => Promise<void>
}) {
  const [title, setTitle] = useState('')
  const [scheduledDate, setScheduledDate] = useState(new Date().toISOString().slice(0, 10))
  const [phase, setPhase] = useState(PHASES[0])
  const [estMinutes, setEstMinutes] = useState('30')
  const [subjectId, setSubjectId] = useState('')
  const [chapterId, setChapterId] = useState('')
  const [error, setError] = useState<unknown>(null)

  const selectedSubject = exam.subjects.find((item) => String(item.id) === subjectId)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    if (!title.trim()) return
    setError(null)
    try {
      await api(`/api/exams/${exam.id}/plan/tasks`, {
        method: 'POST',
        body: JSON.stringify({
          subject_id: subjectId ? Number(subjectId) : null,
          chapter_id: chapterId ? Number(chapterId) : null,
          phase,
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
      <select
        value={phase}
        onChange={(e) => setPhase(e.target.value)}
        className="rounded-lg border border-slate-300 px-2 py-2 text-sm"
      >
        {PHASES.map((item) => (
          <option key={item} value={item}>
            {item}
          </option>
        ))}
      </select>
      <Input
        type="number"
        min={1}
        max={1440}
        value={estMinutes}
        onChange={(e) => setEstMinutes(e.target.value)}
        placeholder="分钟"
      />
      <select
        value={subjectId}
        onChange={(e) => {
          setSubjectId(e.target.value)
          setChapterId('')
        }}
        className="rounded-lg border border-slate-300 px-2 py-2 text-sm"
      >
        <option value="">无科目</option>
        {exam.subjects.map((subject) => (
          <option key={subject.id} value={subject.id}>
            {subject.name}
          </option>
        ))}
      </select>
      <select
        value={chapterId}
        onChange={(e) => setChapterId(e.target.value)}
        disabled={!selectedSubject}
        className="rounded-lg border border-slate-300 px-2 py-2 text-sm disabled:bg-slate-50"
      >
        <option value="">无章节</option>
        {selectedSubject?.chapters.map((chapter) => (
          <option key={chapter.id} value={chapter.id}>
            {chapter.name}
          </option>
        ))}
      </select>
      <Button type="submit" variant="ghost" className="sm:col-span-2">
        添加任务
      </Button>
      <div className="sm:col-span-4">
        <ErrorText error={error} />
      </div>
    </form>
  )
}

function TaskRow({
  task,
  exam,
  onChange,
}: {
  task: PlanTask
  exam: ExamDetail
  onChange: () => Promise<void>
}) {
  const [title, setTitle] = useState(task.title)
  const [scheduledDate, setScheduledDate] = useState(task.scheduled_date)
  const [phase, setPhase] = useState(task.phase)
  const [estMinutes, setEstMinutes] = useState(String(task.est_minutes))
  const [subjectId, setSubjectId] = useState(task.subject_id ? String(task.subject_id) : '')
  const [chapterId, setChapterId] = useState(task.chapter_id ? String(task.chapter_id) : '')
  const [error, setError] = useState<unknown>(null)

  const selectedSubject = exam.subjects.find((item) => String(item.id) === subjectId)

  async function save() {
    setError(null)
    try {
      await api(`/api/plan/tasks/${task.id}`, {
        method: 'PUT',
        body: JSON.stringify({
          title,
          scheduled_date: scheduledDate,
          phase,
          est_minutes: Number(estMinutes),
          subject_id: subjectId ? Number(subjectId) : null,
          chapter_id: chapterId ? Number(chapterId) : null,
        }),
      })
      await onChange()
    } catch (err) {
      setError(err)
    }
  }

  async function remove() {
    if (!window.confirm(`删除任务「${task.title}」？`)) return
    setError(null)
    try {
      await api(`/api/plan/tasks/${task.id}`, { method: 'DELETE' })
      await onChange()
    } catch (err) {
      setError(err)
    }
  }

  return (
    <li className="rounded-lg border border-slate-200 p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-500">
          {task.scheduled_date}
        </span>
        <span
          className={
            task.status === 'done'
              ? 'text-slate-400 line-through'
              : 'font-medium text-slate-800'
          }
        >
          {task.title}
        </span>
        <span className="text-xs text-slate-400">{task.est_minutes} 分钟</span>
        {task.skip_count > 0 && (
          <span className="text-xs text-slate-400">已跳过 {task.skip_count} 次</span>
        )}
      </div>

      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        <Input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          className="text-xs sm:col-span-2"
          aria-label="任务标题"
        />
        <Input
          type="date"
          value={scheduledDate}
          onChange={(e) => setScheduledDate(e.target.value)}
          className="text-xs"
          aria-label="计划日期"
        />
        <select
          value={phase}
          onChange={(e) => setPhase(e.target.value)}
          className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
          aria-label="阶段"
        >
          {[...new Set([...PHASES, phase])].map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
        <Input
          type="number"
          min={1}
          max={1440}
          value={estMinutes}
          onChange={(e) => setEstMinutes(e.target.value)}
          className="text-xs"
          aria-label="预计分钟"
        />
        <div className="flex gap-2">
          <Button variant="ghost" className="px-2 py-1 text-xs" onClick={save}>
            保存
          </Button>
          <Button variant="danger" className="px-2 py-1 text-xs" onClick={remove}>
            删除
          </Button>
        </div>
        <select
          value={subjectId}
          onChange={(e) => {
            setSubjectId(e.target.value)
            setChapterId('')
          }}
          className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
          aria-label="科目"
        >
          <option value="">无科目</option>
          {exam.subjects.map((subject) => (
            <option key={subject.id} value={subject.id}>
              {subject.name}
            </option>
          ))}
        </select>
        <select
          value={chapterId}
          onChange={(e) => setChapterId(e.target.value)}
          disabled={!selectedSubject}
          className="rounded-lg border border-slate-300 px-2 py-1.5 text-xs disabled:bg-slate-50 sm:col-span-2"
          aria-label="章节"
        >
          <option value="">无章节</option>
          {selectedSubject?.chapters.map((chapter) => (
            <option key={chapter.id} value={chapter.id}>
              {chapter.name}
            </option>
          ))}
        </select>
      </div>
      <ErrorText error={error} />
    </li>
  )
}
