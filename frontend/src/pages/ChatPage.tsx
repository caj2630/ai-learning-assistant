import { useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api'
import type { ChatMessage, ChatReply } from '../types'
import { Button, Card, ErrorText, Loading } from '../components/ui'

const QUICK_PROMPTS = [
  '这周该优先复习哪一科？',
  '今天剩下的时间怎么安排？',
  '我有哪些任务已经逾期了？',
  '哪部分内容我掌握得最差？',
]

function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user'
  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      <div
        className={`max-w-[85%] rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
          isUser
            ? 'rounded-br-sm bg-accent text-white'
            : 'rounded-bl-sm border border-slate-200/80 bg-white text-slate-700'
        }`}
      >
        {message.content}
        {!isUser && message.generated_by === 'rules' && (
          <span className="mt-2 block text-[11px] text-slate-400">
            AI 服务不可用，以上为规则生成
          </span>
        )}
      </div>
    </div>
  )
}

export function ChatPage() {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [draft, setDraft] = useState('')
  const bottomRef = useRef<HTMLDivElement>(null)
  const autoSent = useRef(false)

  const messagesQuery = useQuery({
    queryKey: ['chat', 'messages'],
    queryFn: () => api<ChatMessage[]>('/api/chat/messages'),
  })

  const sendMutation = useMutation({
    mutationFn: (content: string) =>
      api<ChatReply>('/api/chat/messages', {
        method: 'POST',
        body: JSON.stringify({ content }),
      }),
    onSuccess: (reply) => {
      queryClient.setQueryData<ChatMessage[]>(['chat', 'messages'], (old) => [
        ...(old ?? []),
        reply.user_message,
        reply.assistant_message,
      ])
    },
  })

  const clearMutation = useMutation({
    mutationFn: () => api('/api/chat/messages', { method: 'DELETE' }),
    onSuccess: () => queryClient.setQueryData(['chat', 'messages'], []),
  })

  const messages = messagesQuery.data ?? []
  const isBusy = sendMutation.isPending

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, isBusy])

  function send(content: string) {
    const text = content.trim()
    if (!text || isBusy) return
    setDraft('')
    sendMutation.mutate(text)
  }

  // 从看板的快捷提问跳进来时，带着 ?q= 直接发一次。
  useEffect(() => {
    const question = searchParams.get('q')
    if (!question || autoSent.current || messagesQuery.isLoading || isBusy) return
    autoSent.current = true
    setSearchParams({}, { replace: true })
    send(question)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams, messagesQuery.isLoading, isBusy])

  return (
    <div className="mx-auto flex h-[calc(100vh-6rem)] max-w-3xl flex-col gap-3">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">AI 对话</h1>
          <p className="text-xs text-slate-500">
            助手会参考你的考试、计划和打卡数据来回答。
          </p>
        </div>
        <Button
          variant="ghost"
          disabled={messages.length === 0 || clearMutation.isPending}
          onClick={() => clearMutation.mutate()}
        >
          清空对话
        </Button>
      </div>

      <Card className="flex min-h-0 flex-1 flex-col p-4">
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
          {messagesQuery.isLoading && <Loading />}

          {!messagesQuery.isLoading && messages.length === 0 && (
            <div className="space-y-3 py-6 text-center">
              <p className="text-sm text-slate-500">问点什么吧，比如：</p>
              <div className="flex flex-wrap justify-center gap-2">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => send(prompt)}
                    className="rounded-full border border-slate-200 px-3 py-1.5 text-xs text-slate-600 transition hover:border-accent-border hover:bg-accent-soft hover:text-accent"
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((message) => (
            <MessageBubble key={message.id} message={message} />
          ))}

          {isBusy && (
            <div className="flex justify-start">
              <div className="rounded-2xl rounded-bl-sm border border-slate-200/80 bg-white px-3.5 py-2.5 text-sm text-slate-400">
                正在思考…
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>

        <ErrorText error={messagesQuery.error} />
        <ErrorText error={sendMutation.error} />
        <ErrorText error={clearMutation.error} />

        <form
          className="mt-3 flex items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault()
            send(draft)
          }}
        >
          <textarea
            value={draft}
            rows={2}
            placeholder="输入你的问题，Enter 发送，Shift+Enter 换行"
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter' && !event.shiftKey) {
                event.preventDefault()
                send(draft)
              }
            }}
            className="min-w-0 flex-1 resize-none rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent-border/60"
          />
          <Button type="submit" disabled={isBusy || draft.trim() === ''}>
            {isBusy ? '发送中…' : '发送'}
          </Button>
        </form>
      </Card>
    </div>
  )
}
