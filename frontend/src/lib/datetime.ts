/**
 * Timestamp helpers for the chat transcript.
 *
 * The API sends naive UTC timestamps ("2026-12-17T08:03:52"). JavaScript
 * reads a date-time string without an offset as *local* time, which would
 * shift every message by the viewer's UTC offset — so the zone is made
 * explicit before parsing.
 */

const HAS_ZONE = /(?:Z|[+-]\d{2}:?\d{2})$/

export function parseTimestamp(value: string): Date | null {
  const date = new Date(HAS_ZONE.test(value) ? value : `${value}Z`)
  return Number.isNaN(date.getTime()) ? null : date
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/**
 * Compact label for a message: the time alone for today, day and time within
 * the same year, and the full date beyond that.
 */
export function formatMessageTime(value: string): string {
  const date = parseTimestamp(value)
  if (!date) return ''

  const now = new Date()
  const time = `${pad(date.getHours())}:${pad(date.getMinutes())}`
  const sameDay =
    date.getFullYear() === now.getFullYear() &&
    date.getMonth() === now.getMonth() &&
    date.getDate() === now.getDate()
  if (sameDay) return time

  const day = `${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
  return date.getFullYear() === now.getFullYear() ? `${day} ${time}` : `${date.getFullYear()}-${day} ${time}`
}

/** Everything the compact label left out, for the tooltip. */
export function formatFullTimestamp(value: string): string {
  const date = parseTimestamp(value)
  return date ? date.toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }) : ''
}

const countFormatter = new Intl.NumberFormat('zh-CN')

export function formatCount(value: number): string {
  return countFormatter.format(value)
}
