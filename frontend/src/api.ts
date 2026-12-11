const API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/+$/, '') ??
  'http://localhost:8000'

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  })

  if (response.status === 204) {
    return undefined as T
  }

  const data = await response.json().catch(() => null)

  if (!response.ok) {
    throw new ApiError(response.status, errorDetail(data, response.status))
  }

  return data as T
}

function errorDetail(data: unknown, status: number): string {
  return data && typeof data === 'object' && 'detail' in data
    ? String((data as { detail: unknown }).detail)
    : `请求失败（${status}）`
}

export interface SseEvent {
  event: string
  data: unknown
}

/** Split a raw SSE text buffer into complete events, keeping any partial tail. */
export function parseSseBuffer(buffer: string): {
  events: SseEvent[]
  rest: string
} {
  const events: SseEvent[] = []
  const blocks = buffer.split('\n\n')
  const rest = blocks.pop() ?? ''

  for (const block of blocks) {
    if (!block.trim()) continue
    let name = 'message'
    let data = ''
    for (const line of block.split('\n')) {
      if (line.startsWith('event:')) name = line.slice(6).trim()
      else if (line.startsWith('data:')) data += line.slice(5).trim()
    }
    if (!data) continue
    try {
      events.push({ event: name, data: JSON.parse(data) })
    } catch {
      // A malformed frame should not kill the whole stream.
    }
  }
  return { events, rest }
}

/**
 * POST to an SSE endpoint and invoke `onEvent` for every server-sent event.
 * Non-2xx responses raise `ApiError` before any event is delivered.
 */
export async function streamSse(
  path: string,
  options: RequestInit,
  onEvent: (event: SseEvent) => void,
): Promise<void> {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    credentials: 'include',
  })

  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new ApiError(response.status, errorDetail(data, response.status))
  }
  if (!response.body) {
    throw new ApiError(response.status, '浏览器不支持流式响应')
  }

  const reader = response.body.getReader()
  // `stream: true` keeps multi-byte characters intact across chunk boundaries.
  const decoder = new TextDecoder('utf-8')
  let buffer = ''

  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })
      const parsed = parseSseBuffer(buffer)
      buffer = parsed.rest
      parsed.events.forEach(onEvent)
    }
    buffer += decoder.decode()
    parseSseBuffer(buffer).events.forEach(onEvent)
  } finally {
    reader.releaseLock()
  }
}
