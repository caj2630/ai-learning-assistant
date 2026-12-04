import { Card, PlaceholderBadge, SectionTitle } from '../ui'

export function ChatPlaceholder() {
  return (
    <Card>
      <SectionTitle action={<PlaceholderBadge />}>AI 对话</SectionTitle>

      <div className="space-y-3">
        <div className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-accent-soft px-3 py-2 text-xs text-slate-600">
          我这周该优先复习哪一科？
        </div>
        <div className="max-w-[85%] rounded-2xl rounded-bl-sm bg-slate-100 px-3 py-2 text-xs leading-relaxed text-slate-500">
          AI 对话能力尚未接入，上线后可以在这里基于你的进度直接提问。
        </div>
      </div>

      <div className="mt-4 flex items-center gap-2">
        <input
          disabled
          placeholder="即将上线"
          className="min-w-0 flex-1 cursor-not-allowed rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-400 outline-none"
        />
        <span
          aria-hidden
          className="flex h-9 w-9 shrink-0 cursor-not-allowed items-center justify-center rounded-lg bg-slate-200 text-slate-400"
        >
          ➤
        </span>
      </div>
    </Card>
  )
}
