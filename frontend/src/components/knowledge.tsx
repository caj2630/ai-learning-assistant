import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, DragEvent, FormEvent, ReactNode } from 'react'
import type {
  ChunkMode,
  ChunkPreset,
  KnowledgeChunk,
  KnowledgeDocument,
  KnowledgeSearchHit,
  KnowledgeSection,
} from '../types'
import { CHUNK_BODY_MAX, CHUNK_MODES, CHUNK_PRESETS, chunkBody } from '../lib/chunking'
import { Button, ErrorText, Field, Input } from './ui'

const ACCEPT = '.md,.txt,.pdf,.docx'
const MAX_TITLE = 200

function formatDate(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('zh-CN')
}

function escapeRegExp(value: string) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

/** Split `text` on query terms so matches can be wrapped in <mark>. */
function highlight(text: string, terms: string[]): ReactNode[] {
  const usable = terms.filter((term) => term.length >= 2)
  if (usable.length === 0) return [text]
  const pattern = new RegExp(`(${usable.map(escapeRegExp).join('|')})`, 'gi')
  return text.split(pattern).map((part, index) =>
    // Odd indices are the captured matches.
    index % 2 === 1 ? (
      <mark key={index} className="rounded bg-accent-soft px-0.5 text-slate-900">
        {part}
      </mark>
    ) : (
      part
    ),
  )
}

export function ChunkErrorBar({ error }: { error: unknown }) {
  if (!error) return null
  const message = error instanceof Error ? error.message : '操作失败'
  return (
    <p
      role="alert"
      className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700"
    >
      {message}
    </p>
  )
}

// --------------------------------------------------------------------------- list

export function DocumentCard({
  document,
  selected,
  onSelect,
}: {
  document: KnowledgeDocument
  selected: boolean
  onSelect: () => void
}) {
  const modeLabel = CHUNK_MODES.find((mode) => mode.value === document.chunk_mode)?.label
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={selected}
      className={`w-full rounded-xl border px-3 py-2.5 text-left transition active:scale-[0.99] focus-visible:ring-2 focus-visible:ring-accent-border focus-visible:outline-none ${
        selected
          ? 'border-accent-border bg-accent-soft'
          : 'border-slate-200/80 bg-white hover:border-accent-border hover:bg-accent-soft/60'
      }`}
    >
      <span className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate text-sm font-medium text-slate-900">
          {document.title}
        </span>
        <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-500">
          {document.source_type === 'upload' ? '上传' : '粘贴'}
        </span>
      </span>
      <span className="mt-1 block text-xs text-slate-500">
        {document.char_count} 字 · {document.chunk_count} 个片段 · {formatDate(document.created_at)}
      </span>
      <span className="mt-1 flex flex-wrap gap-1">
        <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] text-accent">
          {modeLabel ?? document.chunk_mode}
        </span>
        {document.has_manual_edits && (
          <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] text-amber-700">
            已手动编辑
          </span>
        )}
      </span>
    </button>
  )
}

export function QuotaMeter({
  documents,
  chunks,
}: {
  documents: number
  chunks: number
}) {
  return (
    <p className="text-xs text-slate-500">
      已导入 <span className="font-medium text-slate-700">{documents}</span> 篇文档 ·{' '}
      <span className="font-medium text-slate-700">{chunks}</span> 个片段
    </p>
  )
}

export function EmptyState({
  onUpload,
  onPaste,
}: {
  onUpload: () => void
  onPaste: () => void
}) {
  return (
    <div className="rounded-2xl border border-dashed border-slate-300 px-4 py-10 text-center">
      <p className="text-sm text-slate-600">知识库还是空的。</p>
      <p className="mt-1 text-xs text-slate-500">
        导入讲义、笔记或错题整理，AI 对话就能引用它们作答。
      </p>
      <div className="mt-4 flex flex-wrap justify-center gap-2">
        <Button onClick={onUpload}>上传文件</Button>
        <Button variant="ghost" onClick={onPaste}>
          粘贴文本
        </Button>
      </div>
    </div>
  )
}

// --------------------------------------------------------------------------- import

export function SegmentModeControl({
  value,
  onChange,
  disabled = false,
}: {
  value: ChunkMode
  onChange: (mode: ChunkMode) => void
  disabled?: boolean
}) {
  return (
    <fieldset disabled={disabled} className="space-y-1">
      <legend className="text-sm text-slate-600">分段方式</legend>
      <div role="radiogroup" className="grid gap-2 sm:grid-cols-3">
        {CHUNK_MODES.map((mode) => (
          <label
            key={mode.value}
            className={`flex min-h-[44px] cursor-pointer flex-col justify-center rounded-xl border px-3 py-2 transition focus-within:ring-2 focus-within:ring-accent-border ${
              value === mode.value
                ? 'border-accent bg-accent text-white'
                : 'border-slate-200 bg-white text-slate-600 hover:bg-accent-soft'
            } ${disabled ? 'cursor-not-allowed opacity-50' : ''}`}
          >
            <input
              type="radio"
              name="chunk-mode"
              value={mode.value}
              checked={value === mode.value}
              onChange={() => onChange(mode.value)}
              className="sr-only"
            />
            <span className="text-sm font-medium">{mode.label}</span>
            <span
              className={`text-[11px] ${
                value === mode.value ? 'text-white/80' : 'text-slate-500'
              }`}
            >
              {mode.hint}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  )
}

export function PresetPicker({
  value,
  onChange,
  disabled = false,
}: {
  value: ChunkPreset | null
  onChange: (preset: ChunkPreset) => void
  disabled?: boolean
}) {
  return (
    <fieldset disabled={disabled} className="space-y-1">
      <legend className="text-sm text-slate-600">分块档位</legend>
      <div role="radiogroup" className="grid gap-2 sm:grid-cols-3">
        {CHUNK_PRESETS.map((preset) => (
          <label
            key={preset.value}
            className={`flex min-h-[44px] cursor-pointer flex-col justify-center rounded-xl border px-3 py-2 transition focus-within:ring-2 focus-within:ring-accent-border ${
              value === preset.value
                ? 'border-2 border-accent bg-accent-soft'
                : 'border-slate-200 bg-white hover:bg-accent-soft/60'
            } ${disabled ? 'cursor-not-allowed opacity-50' : ''}`}
          >
            <input
              type="radio"
              name="chunk-preset"
              value={preset.value}
              checked={value === preset.value}
              onChange={() => onChange(preset.value)}
              className="sr-only"
            />
            <span className="text-sm font-medium text-slate-900">{preset.label}</span>
            <span className="text-[11px] text-slate-500">
              单片段 ≤ {preset.max} 字 · 重叠 {preset.overlap}
            </span>
          </label>
        ))}
      </div>
      {disabled && <p className="text-xs text-slate-400">自动分段不使用档位。</p>}
    </fieldset>
  )
}

export function UploadDropzone({
  pending,
  error,
  onFile,
}: {
  pending: boolean
  error: unknown
  onFile: (file: File) => void
}) {
  const inputRef = useRef<HTMLInputElement>(null)
  const [dragging, setDragging] = useState(false)

  function handleFiles(files: FileList | null) {
    const file = files?.[0]
    if (file) onFile(file)
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setDragging(false)
    if (pending) return
    handleFiles(event.dataTransfer.files)
  }

  return (
    <div className="space-y-2">
      <div
        onDragOver={(event) => {
          event.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`rounded-xl border border-dashed px-4 py-6 text-center transition ${
          dragging
            ? 'border-accent bg-accent-soft'
            : 'border-slate-300 bg-white hover:border-accent-border'
        }`}
      >
        <p className="text-sm text-slate-600">把文件拖到这里，或选择文件</p>
        <p className="mt-1 text-xs text-slate-500">支持 .md / .txt / .pdf / .docx</p>
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          className="sr-only"
          disabled={pending}
          onChange={(event: ChangeEvent<HTMLInputElement>) => {
            handleFiles(event.target.files)
            event.target.value = ''
          }}
        />
        <Button
          className="mt-3 min-h-[44px]"
          disabled={pending}
          onClick={() => inputRef.current?.click()}
        >
          {pending ? '上传中…' : '选择文件'}
        </Button>
      </div>
      <ErrorText error={error} />
    </div>
  )
}

export function PasteForm({
  pending,
  error,
  onSubmit,
}: {
  pending: boolean
  error: unknown
  onSubmit: (title: string, content: string) => void
}) {
  const [title, setTitle] = useState('')
  const [content, setContent] = useState('')

  function submit(event: FormEvent) {
    event.preventDefault()
    if (!title.trim() || !content.trim()) return
    onSubmit(title.trim(), content.trim())
  }

  return (
    <form className="space-y-3" onSubmit={submit}>
      <Field label="标题">
        <Input
          value={title}
          maxLength={MAX_TITLE}
          placeholder="例如：会计错题整理"
          onChange={(event) => setTitle(event.target.value)}
        />
      </Field>
      <Field label="正文">
        <textarea
          value={content}
          rows={8}
          placeholder="粘贴讲义、笔记或错题内容，段落之间空一行即可"
          onChange={(event) => setContent(event.target.value)}
          className="w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none focus:border-accent focus:ring-2 focus:ring-accent-border/60"
        />
      </Field>
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs text-slate-500">{content.length} 字</span>
        <Button
          type="submit"
          className="min-h-[44px]"
          disabled={pending || !title.trim() || !content.trim()}
        >
          {pending ? '导入中…' : '导入'}
        </Button>
      </div>
      <ErrorText error={error} />
    </form>
  )
}

// --------------------------------------------------------------------------- section tree

function ChunkRow({
  chunk,
  selected,
  onSelect,
}: {
  chunk: KnowledgeChunk
  selected: boolean
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={selected}
      className={`w-full rounded-lg border px-3 py-2 text-left transition focus-visible:ring-2 focus-visible:ring-accent-border focus-visible:outline-none ${
        selected
          ? 'border-l-2 border-accent bg-accent-soft'
          : 'border-slate-200/80 bg-white hover:bg-accent-soft/60'
      }`}
    >
      <span className="text-[11px] text-slate-400">片段 #{chunk.chunk_index}</span>
      <span className="mt-0.5 block truncate text-sm text-slate-700">
        {chunkBody(chunk.content).slice(0, 80)}
      </span>
    </button>
  )
}

export function SectionTree({
  sections,
  chunks,
  selectedIndex,
  highlightSection,
  onSelect,
}: {
  sections: KnowledgeSection[]
  chunks: KnowledgeChunk[]
  selectedIndex: number | null
  highlightSection: number | null
  onSelect: (chunkIndex: number) => void
}) {
  const [collapsed, setCollapsed] = useState<Record<number, boolean>>({})

  if (sections.length === 0) {
    return (
      <div className="max-h-[60vh] space-y-2 overflow-y-auto pr-1">
        {chunks.map((chunk) => (
          <ChunkRow
            key={chunk.id}
            chunk={chunk}
            selected={selectedIndex === chunk.chunk_index}
            onSelect={() => onSelect(chunk.chunk_index)}
          />
        ))}
        {chunks.length === 0 && (
          <p className="rounded-lg bg-slate-50 px-3 py-6 text-center text-sm text-slate-500">
            这篇文档没有分块。
          </p>
        )}
      </div>
    )
  }

  return (
    <div className="max-h-[60vh] space-y-2 overflow-y-auto pr-1">
      {sections.map((section) => {
        const isCollapsed = Boolean(collapsed[section.section_index])
        const chars = section.chunks.reduce((sum, chunk) => sum + chunk.char_count, 0)
        return (
          <div key={section.section_index} className="rounded-xl border border-slate-200/80">
            <button
              type="button"
              aria-expanded={!isCollapsed}
              aria-controls={`section-${section.section_index}`}
              onClick={() =>
                setCollapsed((prev) => ({
                  ...prev,
                  [section.section_index]: !prev[section.section_index],
                }))
              }
              className={`flex min-h-[44px] w-full items-center gap-2 rounded-xl px-3 py-2 text-left transition focus-visible:ring-2 focus-visible:ring-accent-border focus-visible:outline-none ${
                highlightSection === section.section_index ? 'bg-accent-soft' : 'hover:bg-slate-50'
              }`}
            >
              <span aria-hidden className="text-xs text-slate-400">
                {isCollapsed ? '▸' : '▾'}
              </span>
              <span className="min-w-0 flex-1 truncate text-sm font-medium text-slate-900">
                {section.section_heading || '（无标题段落）'}
              </span>
              <span className="shrink-0 text-[11px] text-slate-500">
                {section.chunks.length} 片段 · {chars} 字
              </span>
            </button>
            {!isCollapsed && (
              <div id={`section-${section.section_index}`} className="space-y-1.5 px-2 pb-2">
                {section.chunks.map((chunk) => (
                  <ChunkRow
                    key={chunk.id}
                    chunk={chunk}
                    selected={selectedIndex === chunk.chunk_index}
                    onSelect={() => onSelect(chunk.chunk_index)}
                  />
                ))}
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}

// --------------------------------------------------------------------------- chunk editor

export function ChunkEditor({
  chunk,
  canMerge,
  pending,
  error,
  onSave,
  onSplit,
  onMerge,
}: {
  chunk: KnowledgeChunk
  canMerge: boolean
  pending: boolean
  error: unknown
  onSave: (body: string) => void
  onSplit: (position: number) => void
  onMerge: () => void
}) {
  const [draft, setDraft] = useState(() => chunkBody(chunk.content))
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  // The parent remounts this editor (via `key`) whenever the chunk or the
  // document revision changes, so the draft never has to be reset in an effect.
  const dirty = draft !== chunkBody(chunk.content)
  const tooLong = draft.length > CHUNK_BODY_MAX

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <label htmlFor="chunk-body" className="text-sm font-medium text-slate-900">
          片段 #{chunk.chunk_index} 正文
        </label>
        <span className={`text-xs ${tooLong ? 'text-amber-600' : 'text-slate-500'}`}>
          {draft.length} / {CHUNK_BODY_MAX}
        </span>
      </div>

      <textarea
        id="chunk-body"
        ref={textareaRef}
        value={draft}
        rows={8}
        onChange={(event) => setDraft(event.target.value)}
        className="min-h-[160px] w-full resize-y rounded-lg border border-slate-300 px-3 py-2 text-sm leading-relaxed outline-none focus:border-accent focus:ring-2 focus:ring-accent-border/60"
      />

      <ChunkErrorBar error={error} />

      <div className="flex flex-wrap gap-2">
        <Button
          className="min-h-[44px]"
          disabled={pending || !dirty || tooLong || draft.trim() === ''}
          onClick={() => onSave(draft)}
        >
          {pending ? '保存中…' : '保存'}
        </Button>
        <Button
          variant="ghost"
          className="min-h-[44px]"
          disabled={pending || draft.trim().length < 2}
          onClick={() => onSplit(textareaRef.current?.selectionStart ?? 0)}
        >
          在光标处拆分
        </Button>
        <Button
          variant="ghost"
          className="min-h-[44px]"
          disabled={pending || !canMerge}
          onClick={onMerge}
        >
          与下一片段合并
        </Button>
      </div>

      <p className="text-xs text-slate-500">
        拆分按光标位置切分正文；合并只允许同一父段内相邻的两个片段。
      </p>
    </div>
  )
}

// --------------------------------------------------------------------------- rechunk dialog

export function RechunkDialog({
  open,
  mode,
  preset,
  manualEdits,
  pending,
  error,
  onModeChange,
  onPresetChange,
  onConfirm,
  onClose,
}: {
  open: boolean
  mode: ChunkMode
  preset: ChunkPreset | null
  manualEdits: boolean
  pending: boolean
  error: unknown
  onModeChange: (mode: ChunkMode) => void
  onPresetChange: (preset: ChunkPreset) => void
  onConfirm: () => void
  onClose: () => void
}) {
  const closeRef = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    if (!open) return
    closeRef.current?.focus()
    function onKey(event: KeyboardEvent) {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="rechunk-title"
        className="w-full max-w-lg space-y-4 rounded-2xl border border-slate-200 bg-white p-5 shadow-lg"
      >
        <h2 id="rechunk-title" className="text-base font-semibold text-slate-900">
          重新分段
        </h2>
        <p className="text-sm text-slate-600">
          文档会按新的分段方式重新切分，片段序号与索引一并重建。
        </p>
        {manualEdits && (
          <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-700">
            这篇文档有手动编辑，重新分段会丢弃这些编辑。
          </p>
        )}

        <SegmentModeControl value={mode} onChange={onModeChange} disabled={pending} />
        <PresetPicker
          value={preset}
          onChange={onPresetChange}
          disabled={pending || mode === 'auto'}
        />

        <ChunkErrorBar error={error} />

        <div className="flex justify-end gap-2">
          <Button
            ref={closeRef}
            variant="ghost"
            className="min-h-[44px]"
            disabled={pending}
            onClick={onClose}
          >
            取消
          </Button>
          <Button
            className="min-h-[44px]"
            disabled={pending || (mode === 'custom' && !preset)}
            onClick={onConfirm}
          >
            {pending ? '重新分段中…' : '重新分段'}
          </Button>
        </div>
      </div>
    </div>
  )
}

// --------------------------------------------------------------------------- detail header

export function DocumentHeader({
  document,
  deleting,
  onDelete,
  onRechunk,
}: {
  document: KnowledgeDocument
  deleting: boolean
  onDelete: () => void
  onRechunk: () => void
}) {
  const modeLabel = CHUNK_MODES.find((mode) => mode.value === document.chunk_mode)?.label
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h2 className="truncate text-sm font-semibold text-slate-900">{document.title}</h2>
        <p className="mt-0.5 text-xs text-slate-500">
          {document.source_type === 'upload' ? '上传文件' : '粘贴文本'} · {document.char_count} 字 ·{' '}
          {document.chunk_count} 个片段 · 修订号 {document.revision} ·{' '}
          {formatDate(document.created_at)}
        </p>
        <p className="mt-1 flex flex-wrap gap-1">
          <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] text-accent">
            {modeLabel ?? document.chunk_mode}
            {document.chunk_preset ? ` · ${document.chunk_preset}` : ''}
          </span>
          {document.has_manual_edits && (
            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] text-amber-700">
              已手动编辑
            </span>
          )}
        </p>
      </div>
      <div className="flex gap-2">
        <Button variant="ghost" className="min-h-[44px]" onClick={onRechunk}>
          重新分段
        </Button>
        <Button
          variant="danger"
          className="min-h-[44px]"
          disabled={deleting}
          onClick={onDelete}
        >
          {deleting ? '删除中…' : '删除'}
        </Button>
      </div>
    </div>
  )
}

// --------------------------------------------------------------------------- search

export function SearchResultCard({
  hit,
  terms,
  onOpen,
}: {
  hit: KnowledgeSearchHit
  terms: string[]
  onOpen: () => void
}) {
  const width = Math.max(4, Math.round(Math.min(hit.score, 1) * 100))
  const label =
    hit.section_index !== null
      ? `${hit.title} › ${hit.section_heading || '（无标题段落）'}`
      : `${hit.title} · 片段 #${hit.chunk_index}`

  return (
    <article className="rounded-xl border border-slate-200/80 bg-white px-3 py-2.5">
      <p className="text-sm leading-relaxed whitespace-pre-wrap text-slate-700">
        {highlight(hit.content, terms)}
      </p>
      <div className="mt-2 flex items-center gap-2">
        <button
          type="button"
          onClick={onOpen}
          className="min-w-0 flex-1 truncate text-left text-xs text-accent underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-accent-border focus-visible:outline-none"
        >
          {label}
        </button>
        <span className="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-slate-100">
          <span className="block h-full rounded-full bg-accent" style={{ width: `${width}%` }} />
        </span>
      </div>
    </article>
  )
}

export function SearchSkeleton() {
  return (
    <div className="space-y-2" aria-hidden>
      {[0, 1, 2].map((item) => (
        <div key={item} className="animate-pulse rounded-xl border border-slate-200/80 px-3 py-4">
          <div className="h-3 w-3/4 rounded bg-slate-100" />
          <div className="mt-2 h-3 w-1/2 rounded bg-slate-100" />
        </div>
      ))}
    </div>
  )
}
