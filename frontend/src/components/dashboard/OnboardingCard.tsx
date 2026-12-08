import { Link } from 'react-router-dom'
import { Card } from '../ui'

const STEPS = [
  { title: '创建考试', detail: '填写考试名称、日期与每天能投入的时间。' },
  { title: '生成计划', detail: '让 AI 拆解科目与章节，或手工添加任务。' },
  { title: '每日打卡', detail: '记录时长与掌握度，系统据此给出今日推荐。' },
]

/** 新用户引导：没有考试时占住 Dashboard 顶部，把三步闭环说清楚。 */
export function OnboardingCard() {
  return (
    <Card className="border-accent-border bg-accent-soft">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-slate-900">开始你的第一场备考</h2>
          <p className="mt-1 text-sm text-slate-600">
            三步把「拆计划 → 每天学什么 → 打卡复盘」串成闭环。
          </p>
        </div>
        <Link
          to="/plan"
          className="rounded-lg bg-accent px-3 py-2 text-sm font-medium text-white transition hover:bg-accent-hover"
        >
          去创建考试
        </Link>
      </div>

      <ol className="mt-4 grid gap-3 sm:grid-cols-3">
        {STEPS.map((step, index) => (
          <li key={step.title} className="rounded-xl bg-white/80 p-3">
            <p className="text-xs font-medium text-accent">第 {index + 1} 步</p>
            <p className="mt-0.5 text-sm font-medium text-slate-800">{step.title}</p>
            <p className="mt-1 text-xs leading-relaxed text-slate-500">{step.detail}</p>
          </li>
        ))}
      </ol>
    </Card>
  )
}
