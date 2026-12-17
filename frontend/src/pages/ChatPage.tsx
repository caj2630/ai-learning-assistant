import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, streamSse, ApiError } from '../api'
import type { ChatConversation, ChatMessage, ChatReply } from '../types'
import { Button, Card, ErrorText, Loading } from '../components/ui'
import { CitationList } from '../components/CitationList'
import {
  formatCount,
  formatFullTimestamp,
  formatMessageTime,
} from '../lib/datetime'

const QUICK_PROMPTS = [
  '这周该优先复习哪一科？',
  '今天剩下的时间怎么安排？',
  '我有哪些任务已经逾期了？',
  '哪部分内容我掌握得最差？',
]

/**
 * Token usage of a reply, or null when the provider reported none — a
 * rule-based fallback and an interrupted stream both land here, and showing
 * "0 tokens" for them would be a lie.
 */
function tokenUsage(message: ChatMessage): { label: string; detail: string } | null {
  const { prompt_tokens: prompt, completion_tokens: completion, total_tokens: total } =
    message
  if (prompt === null && completion === null && total === null) return null

  const sum = total ?? (prompt ?? 0) + (completion ?? 0)
  const parts: string[] = []
  if (prompt !== null) parts.push(`输入 ${formatCount(prompt)}`)
  if (completion !== null) parts.push(`输出 ${formatCount(completion)}`)
  return { label: `${formatCount(sum)} tokens`, detail: parts.join(' · ') }
}

function MessageBubble({
  message,
  streaming = false,
}: {
  message: ChatMessage
  streaming?: boolean
}) {
  const isUser = message.role === 'user'
  const usage = streaming ? null : tokenUsage(message)
  const time = formatMessageTime(message.created_at)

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
        {!streaming && (time || usage) && (
          <p
            className={`mt-1 flex items-center gap-1.5 px-1 text-[11px] tabular-nums text-slate-400 ${
              isUser ? 'justify-end' : 'justify-start'
            }`}
          >
            {time && (
              <time dateTime={message.created_at} title={formatFullTimestamp(message.created_at)}>
                {time}
              </time>
            )}
            {time && usage && (
              <span aria-hidden className="text-slate-300">
                ·
              </span>
            )}
            {usage && <span title={usage.detail}>{usage.label}</span>}
          </p>
        )}
      </div>
    </div>
  )
}

interface Pending {
  conversationId: number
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

  const conversationsQuery = useQuery({
    queryKey: ['chat', 'conversations'],
    queryFn: () => api<ChatConversation[]>('/api/chat/conversations'),
  })
  // Memoised so the selection effect below does not re-run on every render.
  const conversations = useMemo(
    () => conversationsQuery.data ?? [],
    [conversationsQuery.data],
  )

  const rawId = Number(searchParams.get('c'))
  const currentId = Number.isInteger(rawId) && rawId > 0 ? rawId : null
  const currentConversation =
    conversations.find((item) => item.id === currentId) ?? null

  const selectConversation = useCallback(
    (id: number | null, replace = true) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          if (id === null) next.delete('c')
          else next.set('c', String(id))
          return next
        },
        { replace },
      )
    },
    [setSearchParams],
  )

  // Keep the URL pointing at a conversation that exists: on first load, and
  // after the selected one was deleted or turned out not to be ours.
  useEffect(() => {
    if (!conversationsQuery.isSuccess) return
    if (conversations.length === 0) {
      if (currentId !== null) selectConversation(null)
      return
    }
    if (currentId === null || !conversations.some((item) => item.id === currentId)) {
      selectConversation(conversations[0].id)
    }
  }, [conversationsQuery.isSuccess, conversations, currentId, selectConversation])

  const messagesQuery = useQuery({
    queryKey: ['chat', 'messages', currentId],
    queryFn: () =>
      api<ChatMessage[]>(`/api/chat/messages?conversation_id=${currentId}`),
    enabled: currentId !== null,
  })

  const messages = messagesQuery.data ?? []
  const isBusy = pending !== null
  // Mirrors `pending.user` so event handlers can read it without going through
  // a state updater (updaters must stay pure — StrictMode calls them twice).
  const pendingUserRef = useRef<ChatMessage | null>(null)

  const createMutation = useMutation({
    mutationFn: () =>
      api<ChatConversation>('/api/chat/conversations', { method: 'POST' }),
    onSuccess: (created) => {
      // The endpoint is idempotent: it hands back the empty conversation that
      // already exists and deletes the other empty ones. The cached list can no
      // longer be trusted, so let the server supply the authoritative one —
      // patching it here would leave entries that now 404.
      selectConversation(created.id)
      void queryClient.invalidateQueries({ queryKey: ['chat', 'conversations'] })
      queryClient.removeQueries({ queryKey: ['chat', 'messages'] })
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) =>
      api(`/api/chat/conversations/${id}`, { method: 'DELETE' }),
    onSuccess: (_result, id) => {
      queryClient.setQueryData<ChatConversation[]>(['chat', 'conversations'], (old) =>
        (old ?? []).filter((item) => item.id !== id),
      )
      queryClient.removeQueries({ queryKey: ['chat', 'messages', id] })
      if (currentId === id) {
        const remaining =
          queryClient.getQueryData<ChatConversation[]>(['chat', 'conversations']) ?? []
        selectConversation(remaining[0]?.id ?? null)
      }
    },
  })

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [messages.length, pending?.assistant.content])

  // Abandon the stream if the page unmounts mid-answer.
  useEffect(() => () => abortRef.current?.abort(), [])

  const commit = useCallback(
    (conversationId: number, user: ChatMessage, assistant: ChatMessage) => {
      queryClient.setQueryData<ChatMessage[]>(
        ['chat', 'messages', conversationId],
        (old) => [...(old ?? []), user, assistant],
      )
    },
    [queryClient],
  )

  const send = useCallback(
    async (raw: string) => {
      const text = raw.trim()
      if (!text || abortRef.current) return

      setDraft('')
      setError(null)

      let conversationId = currentId
      if (conversationId === null) {
        try {
          const created = await createMutation.mutateAsync()
          conversationId = created.id
        } catch (err) {
          setError(err)
          return
        }
      }

      const controller = new AbortController()
      abortRef.current = controller

      // Optimistic bubbles; replaced by the server's records as events arrive.
      const optimisticUser: ChatMessage = {
        id: -1,
        role: 'user',
        content: text,
        generated_by: 'llm',
        citations: [],
        prompt_tokens: null,
        completion_tokens: null,
        total_tokens: null,
        created_at: new Date().toISOString(),
      }
      pendingUserRef.current = optimisticUser
      setPending({
        conversationId,
        user: optimisticUser,
        assistant: {
          id: -2,
          role: 'assistant',
          content: '',
          generated_by: 'llm',
          citations: [],
          prompt_tokens: null,
          completion_tokens: null,
          total_tokens: null,
          created_at: new Date().toISOString(),
        },
      })

      const body = JSON.stringify({
        content: text,
        conversation_id: conversationId,
        use_knowledge: useKnowledge,
      })

      try {
        let sawDone = false
        await streamSse(
          '/api/chat/messages/stream',
          { method: 'POST', body, signal: controller.signal },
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
              commit(conversationId, pendingUserRef.current ?? optimisticUser, saved)
              setPending(null)
            } else if (event === 'error') {
              setError(new Error((data as { detail: string }).detail))
            }
          },
        )
        if (!sawDone) {
          // Cut short: re-read the server's version of the truth.
          await queryClient.invalidateQueries({
            queryKey: ['chat', 'messages', conversationId],
          })
        }
      } catch (err) {
        if (controller.signal.aborted) {
          await queryClient.invalidateQueries({
            queryKey: ['chat', 'messages', conversationId],
          })
        } else if (
          err instanceof ApiError &&
          (err.status === 404 || err.status === 405)
        ) {
          // Backend without the streaming route — fall back to the blocking one.
          const reply = await api<ChatReply>('/api/chat/messages', {
            method: 'POST',
            body,
          })
          commit(conversationId, reply.user_message, reply.assistant_message)
        } else {
          setError(err)
        }
      } finally {
        abortRef.current = null
        pendingUserRef.current = null
        setPending(null)
        // Title and ordering change once the first message lands.
        void queryClient.invalidateQueries({ queryKey: ['chat', 'conversations'] })
      }
    },
    [commit, createMutation, currentId, queryClient, useKnowledge],
  )

  function stop() {
    abortRef.current?.abort()
  }

  function handleDelete(conversation: ChatConversation) {
    const confirmed = window.confirm(
      `删除会话「${conversation.title}」及其全部消息？`,
    )
    if (!confirmed) return
    deleteMutation.mutate(conversation.id)
  }

  // 从看板的快捷提问跳进来时，带着 ?q= 直接发一次。
  useEffect(() => {
    const question = searchParams.get('q')
    if (!question || autoSent.current || conversationsQuery.isLoading || isBusy) return
    autoSent.current = true
    setSearchParams({}, { replace: true })
    void send(question)
  }, [searchParams, conversationsQuery.isLoading, isBusy, setSearchParams, send])

  // A stream started in another conversation must not leak into this one.
  const pendingHere =
    pending && pending.conversationId === currentId ? pending : null
  const showEmptyState =
    currentId === null ||
    (!messagesQuery.isLoading && messages.length === 0 && !pendingHere)

  return (
    <div className="mx-auto flex h-[calc(100vh-6rem)] max-w-5xl gap-3">
      <Card className="flex w-60 shrink-0 flex-col p-3">
        <Button
          onClick={() => createMutation.mutate()}
          disabled={createMutation.isPending || isBusy}
        >
          新建对话
        </Button>

        <div className="mt-3 min-h-0 flex-1 space-y-1 overflow-y-auto pr-1">
          {conversationsQuery.isLoading && <Loading />}

          {!conversationsQuery.isLoading && conversations.length === 0 && (
            <p className="px-2 py-4 text-xs text-slate-400">还没有会话</p>
          )}

          {conversations.map((conversation) => {
            const active = conversation.id === currentId
            return (
              <div
                key={conversation.id}
                className={`flex items-center gap-1 rounded-xl px-2 py-2 transition ${
                  active ? 'bg-accent-soft' : 'hover:bg-slate-100'
                }`}
              >
                <button
                  type="button"
                  onClick={() => selectConversation(conversation.id, false)}
                  className="min-w-0 flex-1 text-left"
                >
                  <span
                    className={`block truncate text-sm ${
                      active ? 'font-medium text-accent' : 'text-slate-700'
                    }`}
                    title={conversation.title}
                  >
                    {conversation.title}
                  </span>
                  <span className="text-[11px] text-slate-400">
                    {conversation.message_count} 条消息
                  </span>
                </button>
                <button
                  type="button"
                  aria-label={`删除会话 ${conversation.title}`}
                  onClick={() => handleDelete(conversation)}
                  disabled={deleteMutation.isPending}
                  className="shrink-0 rounded-lg px-1.5 py-1 text-xs text-slate-400 transition hover:bg-red-50 hover:text-red-600 disabled:opacity-50"
                >
                  ✕
                </button>
              </div>
            )
          })}
        </div>

        <ErrorText error={conversationsQuery.error} />
        <ErrorText error={createMutation.error} />
        <ErrorText error={deleteMutation.error} />
      </Card>

      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <div>
          <h1 className="truncate text-xl font-semibold text-slate-900">
            {currentConversation?.title ?? 'AI 对话'}
          </h1>
          <p className="text-xs text-slate-500">
            助手会参考你的考试、计划和打卡数据来回答。
          </p>
        </div>

        <Card className="flex min-h-0 flex-1 flex-col p-4">
          <div className="min-h-0 flex-1 space-y-3 overflow-y-auto pr-1">
            {currentId !== null && messagesQuery.isLoading && <Loading />}

            {showEmptyState && (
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

            {pendingHere && (
              <>
                <MessageBubble message={pendingHere.user} />
                {pendingHere.assistant.content ? (
                  <MessageBubble message={pendingHere.assistant} streaming />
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
    </div>
  )
}
