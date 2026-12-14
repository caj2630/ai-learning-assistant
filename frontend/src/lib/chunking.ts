import type { ChunkMode, ChunkPreset } from '../types'

/** Presets as the backend defines them; kept here so the cards show real numbers. */
export const CHUNK_PRESETS: { value: ChunkPreset; label: string; max: number; overlap: number }[] = [
  { value: 'fine', label: '精细', max: 400, overlap: 60 },
  { value: 'standard', label: '标准', max: 600, overlap: 80 },
  { value: 'coarse', label: '粗', max: 1200, overlap: 120 },
]

export const CHUNK_MODES: { value: ChunkMode; label: string; hint: string }[] = [
  { value: 'auto', label: '自动', hint: '按段落自动聚合' },
  { value: 'parent-child', label: '父子', hint: '按章节标题分父段' },
  { value: 'custom', label: '自定义', hint: '自选分块档位' },
]

/** Backend cap on a single chunk body accepted by the edit endpoint. */
export const CHUNK_BODY_MAX = 1200

const PREFIX = /^【[^】]*】\n?/

/**
 * Strip the server-generated `【title › heading】` label so the editor shows
 * the body only. The server rewrites the prefix on save, so a body that has
 * no prefix is left untouched.
 */
export function chunkBody(content: string): string {
  return content.replace(PREFIX, '')
}
