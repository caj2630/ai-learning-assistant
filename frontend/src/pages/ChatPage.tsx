import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, streamSse, ApiError } from '../api'
import type { ChatMessage, ChatReply } from '../types'
import { Button, Card, ErrorText, Loading } from '../components/ui'
import { CitationList } from '../components/CitationList'

const QUICK_PROMPTS = [
  '这周该优先复习哪一科？',
  '今天剩下的时间怎么安排？',
  '我有哪些任务已经逾期了？',
  '哪部分内容我掌握得最差？',
]

function MessageBubble({
  message,
  streaming = false,
}: {
  message: ChatMessage
  streaming?: boolean
}) {
  const isUser = message.role === 'user'
  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      <div className="max-w-[85%]">
        <div
          className={`rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed whitespace-pre-wrap ${
            isUser
              ? 'rounded-br-sm bg-accent text-white'
              : 'rounded-bl-sm border border-slate-200/80 bg-white text-slate-700'
          }`}
        >
          {message.content}
          {streaming && (
            <span
              aria-hidden
              className="ml-0.5 inline-block h-3.5 w-1.5 translate-y-0.5 animate-pulse rounded-sm bg-slate-400"
            />
          )}
          {!isUser && !streaming && message.generated_by === 'rules' && (
            <span className="mt-2 block text-[11px] text-slate-400">
              AI 服务不可用，以上为规则生成
            </span>
          )}
        </div>
        {!isUser && !streaming && <CitationList citations={message.citations} />}
      </div>
    </div>
  )
}

interface Pending {
  user: ChatMessage
  assistant: ChatMessage
}

export function ChatPage() {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [draft, setDraft] = useState('')
  const [useKnowledge, setUseKnowledge] = useState(true)
  const [pending, setPending] = useState<Pending | null>(null)
  const [error, setError] = useState<unknown>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const autoSent = useRef(false)
  const abortRef = useRef<AbortController | null>(null)

  const messagesQuery = useQuery({
    queryKey: ['chat', 'messages'],
    queryFn: () => api<ChatMessage[]>('/api/chat/messages'),
  })

  const clearMutation = useMutation({
    mutationFn: () => api('/api/chat/messages', { method: 'DELETE' }),
    onSuccess: () => queryClient.setQueryData(['chat', 'messages'], []),
  })

  const messages = messagesQuery.data ?? []
  const isBusy = pending !== null
  // Mirrors `pending.user` so event handlers can read it without going through
  // a state updater (updaters must stay pure — StrictMode calls them twice).
  const pendingUserRef = useRef<ChatMessage | null>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, pending?.assistant.content])

  // Abandon the stream if the page unmounts mid-answer.
  useEffect(() => () => abortRef.current?.abort(), [])

  const commit = useCallback(
    (user: ChatMessage, assistant: ChatMessage) => {
      queryClient.setQueryData<ChatMessage[]>(['chat', 'messages'], (old) => [
        ...(old ?? []),
        user,
        assistant,
      ])
    },
    [queryClient],
  )

  const send = useCallback(
    async (raw: string) => {
      const text = raw.trim()
      if (!text || abortRef.current) return

      setDraft('')
      setError(null)
      const controller = new AbortController()
      abortRef.current = controller

      // Optimistic bubbles; replaced by the server's records as events arrive.
      const optimisticUser: ChatMessage = {
        id: -1,
        role: 'user',
        content: text,
        generated_by: 'llm',
        citations: [],
        created_at: new Date().toISOString(),
      }
      pendingUserRef.current = optimisticUser
      setPending({
        user: optimisticUser,
        assistant: {
          id: -2,
          role: 'assistant',
          content: '',
          generated_by: 'llm',
          citations: [],
          created_at: new Date().toISOString(),
        },
      })

      try {
        let sawDone = false
        await streamSse(
          '/api/chat/messages/stream',
          {
            method: 'POST',
            body: JSON.stringify({ content: text, use_knowledge: useKnowledge }),
            signal: controller.signal,
          },
          ({ event, data }) => {
            if (event === 'meta') {
              const saved = (data as { user_message: ChatMessage }).user_message
              pendingUserRef.current = saved
              setPending((prev) => (prev ? { ...prev, user: saved } : prev))
            } else if (event === 'delta') {
              const chunk = (data as { text: string }).text
              setPending((prev) =>
                prev
                  ? {
                      ...prev,
                      assistant: {
                        ...prev.assistant,
                        content: prev.assistant.content + chunk,
                      },
                    }
                  : prev,
              )
            } else if (event === 'done') {
              const saved = (data as { assistant_message: ChatMessage })
                .assistant_message
              sawDone = true
              commit(pendingUserRef.current ?? optimisticUser, saved)
              setPending(null)
            } else if (event === 'error') {
              setError(new Error((data as { detail: string }).detail))
            }
          },
        )
        if (!sawDone) {
          // Cut short: re-read the server's version of the truth.
          await queryClient.invalidateQueries({ queryKey: ['chat', 'messages'] })
        }
      } catch (err) {
        if (controller.signal.aborted) {
          await queryClient.invalidateQueries({ queryKey: ['chat', 'messages'] })
        } else if (
          err instanceof ApiError &&
          (err.status === 404 || err.status === 405)
        ) {
          // Backend without the streaming route — fall back to the blocking one.
          const reply = await api<ChatReply>('/api/chat/messages', {
            method: 'POST',
            body: JSON.stringify({ content: text, use_knowledge: useKnowledge }),
          })
          commit(reply.user_message, reply.assistant_message)
        } else {
          setError(err)
        }
      } finally {
        abortRef.current = null
        pendingUserRef.current = null
        setPending(null)
      }
    },
    [commit, queryClient, useKnowledge],
  )

  function stop() {
    abortRef.current?.abort()
  }

  // 从看板的快捷提问跳进来时，带着 ?q= 直接发一次。
  useEffect(() => {
    const question = searchParams.get('q')
    if (!question || autoSent.current || messagesQuery.isLoading || isBusy) return
    autoSent.current = true
    setSearchParams({}, { replace: true })
    void send(question)
  }, [searchParams, messagesQuery.isLoading, isBusy, setSearchParams, send])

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
          disabled={messages.length === 0 || clearMutation.isPending || isBusy}
          onClick={() => clearMutation.mutate()}
        >
          清空对话
        </Button>
      </div>

      <Card className="flex min-h-0 flex-1 flex-col p-4">
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
          {messagesQuery.isLoading && <Loading />}

          {!messagesQuery.isLoading && messages.length === 0 && !pending && (
            <div className="space-y-3 py-6 text-center">
              <p className="text-sm text-slate-500">问点什么吧，比如：</p>
              <div className="flex flex-wrap justify-center gap-2">
                {QUICK_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => void send(prompt)}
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

          {pending && (
            <>
              <MessageBubble message={pending.user} />
              {pending.assistant.content ? (
                <MessageBubble message={pending.assistant} streaming />
              ) : (
                <div className="flex justify-start">
                  <div className="rounded-2xl rounded-bl-sm border border-slate-200/80 bg-white px-3.5 py-2.5 text-sm text-slate-400">
                    正在思考…
                  </div>
                </div>
              )}
            </>
          )}

          <div ref={bottomRef} />
        </div>

        <ErrorText error={messagesQuery.error} />
        <ErrorText error={error} />
        <ErrorText error={clearMutation.error} />

        <form
          className="mt-3 space-y-2"
          onSubmit={(event) => {
            event.preventDefault()
            void send(draft)
          }}
        >
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={useKnowledge}
              disabled={isBusy}
              onChange={(event) => setUseKnowledge(event.target.checked)}
              className="h-4 w-4 accent-[var(--color-accent)]"
            />
            引用知识库作答
          </label>
          <div className="flex items-end gap-2">
            <textarea
              value={draft}
              rows={2}
              disabled={isBusy}
              placeholder="输入你的问题，Enter 发送，Shift+Enter 换行"
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey) {
                  event.preventDefault()
                  void send(draft)
                }
              }}
              className="min-w-0 flex-1 resize-none rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent-border/60 disabled:bg-slate-50 disabled:text-slate-400"
            />
            {isBusy ? (
              <Button type="button" variant="ghost" onClick={stop}>
                停止生成
              </Button>
            ) : (
              <Button type="submit" disabled={draft.trim() === ''}>
                发送
              </Button>
            )}
          </div>
        </form>
      </Card>
    </div>
  )
}
