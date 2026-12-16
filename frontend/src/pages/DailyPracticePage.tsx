import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, fetchDailyPractice } from '../api'
import type { DailyGoal, DailyPractice, PlanTask } from '../types'
import { Button, Card, Empty, ErrorText, Loading } from '../components/ui'

function countdown(goal: DailyGoal): string {
  return goal.days_left === 0 ? '今天考试' : `还有 ${goal.days_left} 天`
}

function sourceLabel(practice: DailyPractice): string {
  if (practice.source_name) {
    const license = practice.license ? ` · ${practice.license} 许可` : ''
    return `来源：${practice.source_name}${license}`
  }
  const refs = [...new Set(practice.references.map((ref) => ref.title))]
  return `来源：AI 生成${refs.length > 0 ? ` · 参考资料：${refs.join('、')}` : ''}`
}

function knowledgeContent(practice: DailyPractice): string {
  const parts = [practice.body]
  if (practice.answer) parts.push(`参考答案：\n${practice.answer}`)
  if (practice.explanation) parts.push(`解析：\n${practice.explanation}`)
  if (practice.source_name && practice.source_url) {
    parts.push(
      `来源：${practice.source_name}（${practice.license ?? '未知许可'}）\n${practice.source_url}`,
    )
  } else {
    const refs = [...new Set(practice.references.map((ref) => ref.title))]
    parts.push(`来源：AI 生成${refs.length > 0 ? `；参考资料：${refs.join('、')}` : ''}`)
  }
  return parts.join('\n\n')
}

export function DailyPracticePage() {
  const queryClient = useQueryClient()
  const [actionError, setActionError] = useState<unknown>(null)
  const [adoptedKey, setAdoptedKey] = useState<string | null>(null)
  const [savedKey, setSavedKey] = useState<string | null>(null)

  const practiceQuery = useQuery({
    queryKey: ['daily', 'practice'],
    queryFn: fetchDailyPractice,
  })

  const adopt = useMutation({
    mutationFn: ({
      examId,
      subjectId,
      title,
      date,
    }: {
      examId: number
      subjectId: number | null
      title: string
      date: string
    }) =>
      api<PlanTask>(`/api/exams/${examId}/plan/tasks`, {
        method: 'POST',
        body: JSON.stringify({
          subject_id: subjectId,
          scheduled_date: date,
          title,
          est_minutes: 30,
        }),
      }),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
        queryClient.invalidateQueries({ queryKey: ['plan'] }),
        queryClient.invalidateQueries({ queryKey: ['logs'] }),
        queryClient.invalidateQueries({ queryKey: ['recommendations'] }),
      ])
    },
  })

  const save = useMutation({
    mutationFn: ({ title, content }: { title: string; content: string }) =>
      api('/api/knowledge/documents/text', {
        method: 'POST',
        body: JSON.stringify({ title, content }),
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['knowledge'] })
    },
  })

  const data = practiceQuery.data

  async function handleAdopt(goal: DailyGoal, practice: DailyPractice) {
    if (!data) return
    const key = `${data.date}:${goal.exam_id}`
    setActionError(null)
    try {
      await adopt.mutateAsync({
        examId: goal.exam_id,
        subjectId: practice.subject_id,
        title: `${goal.goal_name}·每日一练：${practice.title}`,
        date: data.date,
      })
      setAdoptedKey(key)
    } catch (err) {
      setActionError(err)
    }
  }

  async function handleSave(goal: DailyGoal, practice: DailyPractice) {
    if (!data) return
    const key = `${data.date}:${goal.exam_id}`
    setActionError(null)
    try {
      await save.mutateAsync({
        title: `${goal.goal_name}·每日一练：${practice.title}`,
        content: knowledgeContent(practice),
      })
      setSavedKey(key)
    } catch (err) {
      setActionError(err)
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-xl font-semibold text-slate-900">每日一练</h1>
        {data && (
          <span className="rounded-full bg-slate-100 px-3 py-1 text-xs text-slate-600">
            {data.date}
          </span>
        )}
      </div>

      {practiceQuery.isLoading && <Loading />}
      <ErrorText error={practiceQuery.error} />
      <ErrorText error={actionError} />

      {data && data.goals.length === 0 && (
        <Empty>
          还没有学习目标，
          <Link to="/plan" className="text-accent underline">
            去创建学习计划
          </Link>
          。
        </Empty>
      )}

      {data?.goals.map((goal) => {
        const practice = goal.practice
        const key = `${data.date}:${goal.exam_id}`
        const adopted = adoptedKey === key
        const saved = savedKey === key
        const hasAnswer = Boolean(practice?.answer) || Boolean(practice?.explanation)

        return (
          <Card key={goal.exam_id}>
            <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <h2 className="text-base font-semibold text-slate-900">{goal.goal_name}</h2>
                <p className="text-xs text-slate-500">
                  {goal.exam_date} · {countdown(goal)}
                </p>
              </div>
              {practice && (
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs text-slate-500">
                  {practice.generated_by === 'source' ? '题库练习' : 'AI 生成'}
                </span>
              )}
            </div>

            {!practice && (
              <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-700">
                今日练习暂不可用，可稍后重试。
              </p>
            )}

            {practice && (
              <div className="space-y-3">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-medium text-slate-800">{practice.title}</h3>
                  {practice.subject_name && (
                    <span className="rounded-full bg-accent-soft px-2 py-0.5 text-xs text-accent">
                      {practice.subject_name}
                    </span>
                  )}
                </div>
                <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4">
                  <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-700">
                    {practice.body}
                  </p>
                </div>
                {hasAnswer && (
                  <details className="rounded-xl border border-slate-200 bg-white p-3">
                    <summary className="cursor-pointer text-sm font-medium text-accent">
                      查看参考答案与解析
                    </summary>
                    <div className="mt-3 space-y-2 text-sm text-slate-700">
                      {practice.answer && (
                        <p className="whitespace-pre-wrap">
                          <span className="font-medium text-slate-900">参考答案：</span>
                          {practice.answer}
                        </p>
                      )}
                      {practice.explanation && (
                        <p className="whitespace-pre-wrap">
                          <span className="font-medium text-slate-900">解析：</span>
                          {practice.explanation}
                        </p>
                      )}
                    </div>
                  </details>
                )}
                <p className="text-xs text-slate-500">
                  {practice.source_name && practice.source_url ? (
                    <>
                      来源：
                      <a
                        href={practice.source_url}
                        target="_blank"
                        rel="noreferrer"
                        className="text-accent hover:underline"
                      >
                        {practice.source_name}
                      </a>
                      {practice.license ? ` · ${practice.license} 许可` : ''}
                    </>
                  ) : (
                    sourceLabel(practice)
                  )}
                </p>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    onClick={() => handleAdopt(goal, practice)}
                    disabled={adopted || adopt.isPending}
                  >
                    {adopted ? '已加入今日计划' : adopt.isPending ? '添加中…' : '加入今日计划'}
                  </Button>
                  <Button
                    variant="ghost"
                    onClick={() => handleSave(goal, practice)}
                    disabled={saved || save.isPending}
                  >
                    {saved ? '已存入知识库' : save.isPending ? '保存中…' : '存入知识库'}
                  </Button>
                </div>
                {adopted && <p className="text-sm text-emerald-600">已加入今日计划。</p>}
                {saved && (
                  <p className="text-sm text-emerald-600">
                    已存入知识库，可在知识库页面查看，AI 对话也会引用。
                  </p>
                )}
              </div>
            )}
          </Card>
        )
      })}
    </div>
  )
}
