import { useState } from 'react'
import type { FormEvent } from 'react'
import { Button, Card, Empty, ErrorText, Input, Loading, SectionTitle } from '../ui'
import type { Exam } from '../../types'
import type { TodayTask } from '../../hooks/useDashboardData'

export function TodayTasksCard({
  tasks,
  exams,
  isLoading,
  error,
  isToggling,
  isAdding,
  onToggle,
  onAdd,
}: {
  tasks: TodayTask[]
  exams: Exam[]
  isLoading: boolean
  error: unknown
  isToggling: boolean
  isAdding: boolean
  onToggle: (taskId: number, completed: boolean) => void
  onAdd: (title: string) => void
}) {
  const [title, setTitle] = useState('')
  const targetExam = exams[0]

  function handleSubmit(event: FormEvent) {
    event.preventDefault()
    const trimmed = title.trim()
    if (!trimmed) return
    onAdd(trimmed)
    setTitle('')
  }

  return (
    <Card>
      <SectionTitle
        action={
          <span className="text-xs text-slate-400">
            完成 {tasks.filter((t) => t.status === 'done').length} / {tasks.length}
          </span>
        }
      >
        今日学习目标
      </SectionTitle>

      {isLoading && <Loading />}
      <ErrorText error={error} />

      {!isLoading && tasks.length === 0 && <Empty>今天没有计划任务。</Empty>}

      {tasks.length > 0 && (
        <ul className="space-y-2">
          {tasks.map((task) => {
            const done = task.status === 'done'
            return (
              <li key={task.id} className="flex items-start gap-2.5">
                <input
                  type="checkbox"
                  checked={done}
                  disabled={isToggling}
                  onChange={(e) => onToggle(task.id, e.target.checked)}
                  className="mt-0.5 h-4 w-4 shrink-0 accent-[#f97316]"
                  aria-label={`标记「${task.title}」为${done ? '未完成' : '已完成'}`}
                />
                <div className="min-w-0 flex-1">
                  <p className={`text-sm ${done ? 'text-slate-400 line-through' : 'text-slate-800'}`}>
                    {task.title}
                  </p>
                  <p className="text-[11px] text-slate-400">
                    {task.exam_name} · {task.est_minutes} 分钟
                  </p>
                </div>
              </li>
            )
          })}
        </ul>
      )}

      <form className="mt-4 flex gap-2" onSubmit={handleSubmit}>
        <Input
          placeholder={targetExam ? '快速添加今日任务' : '先创建考试才能添加任务'}
          value={title}
          disabled={!targetExam}
          onChange={(e) => setTitle(e.target.value)}
        />
        <Button type="submit" disabled={!targetExam || isAdding || !title.trim()}>
          添加
        </Button>
      </form>
      {targetExam && exams.length > 1 && (
        <p className="mt-1.5 text-[11px] text-slate-400">将添加到：{targetExam.name}</p>
      )}
    </Card>
  )
}
