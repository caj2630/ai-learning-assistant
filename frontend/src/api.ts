import type { DailyPracticeList, Weather } from './types'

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

/**
 * The request never produced a response: the backend is down, the host is
 * unreachable, or the browser blocked it before any headers came back.
 *
 * Browsers report all of these as a bare `TypeError: Failed to fetch`, and a
 * cross-origin failure surfaces as a CORS error even when the real cause is a
 * refused connection. This class replaces that with something a user can act on.
 */
export class NetworkError extends Error {
  constructor(
    message = '无法连接服务器，请确认后端已启动（默认 http://localhost:8000）',
  ) {
    super(message)
    this.name = 'NetworkError'
  }
}

/**
 * `fetch` that turns transport failures into `NetworkError`.
 *
 * Aborts are rethrown untouched: callers rely on `signal.aborted` to tell a
 * deliberate cancel apart from a genuine connection failure.
 */
async function request(url: string, options: RequestInit): Promise<Response> {
  try {
    return await fetch(url, options)
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new NetworkError()
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers)
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const response = await request(`${API_BASE}${path}`, {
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

/**
 * POST a `FormData` body. Unlike `api()`, the `Content-Type` header is left to
 * the browser so the multipart boundary is set correctly.
 */
export async function apiUpload<T>(path: string, formData: FormData): Promise<T> {
  const response = await request(`${API_BASE}${path}`, {
    method: 'POST',
    body: formData,
    credentials: 'include',
  })

  const data = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(response.status, errorDetail(data, response.status))
  }
  return data as T
}

/** 按学习目标分组的今日每日一练；缺失目标会在请求时由后端补生成。 */
export function fetchDailyPractice(): Promise<DailyPracticeList> {
  return api<DailyPracticeList>('/api/daily/practice')
}

/** 问候卡当前天气；外部服务故障时后端返回降级对象而非报错。 */
export function fetchWeather(): Promise<Weather> {
  return api<Weather>('/api/weather')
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
 *
 * A connection that drops *mid-stream* also raises `NetworkError` — the reader
 * rejects rather than returning `done`, and a truncated answer is not a
 * successful answer.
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

  const response = await request(`${API_BASE}${path}`, {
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
      let done: boolean
      let value: Uint8Array | undefined
      try {
        ;({ done, value } = await reader.read())
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') throw err
        throw new NetworkError('连接中断，回复可能不完整')
      }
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
