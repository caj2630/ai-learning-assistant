import { Link, useNavigate } from 'react-router-dom'
import { Card, SectionTitle } from '../ui'

const QUICK_PROMPTS = ['这周该优先复习哪一科？', '今天剩下的时间怎么安排？', '我有哪些任务逾期了？']

export function ChatEntryCard() {
  const navigate = useNavigate()

  return (
    <Card>
      <SectionTitle
        action={
          <Link to="/chat" className="text-xs text-accent hover:underline">
            进入对话 →
          </Link>
        }
      >
        AI 对话
      </SectionTitle>

      <p className="text-sm text-slate-600">
        直接问备考安排，助手会结合你的考试、计划和打卡数据回答。
      </p>

      <div className="mt-3 flex flex-wrap gap-2">
        {QUICK_PROMPTS.map((prompt) => (
          <button
            key={prompt}
            type="button"
            onClick={() => navigate(`/chat?q=${encodeURIComponent(prompt)}`)}
            className="rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 transition hover:border-accent-border hover:bg-accent-soft hover:text-accent"
          >
            {prompt}
          </button>
        ))}
      </div>
    </Card>
  )
}
