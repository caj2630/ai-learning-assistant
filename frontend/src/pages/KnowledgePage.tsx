import { useState } from 'react'
import type { FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, apiUpload } from '../api'
import type {
  ChunkMode,
  ChunkPreset,
  KnowledgeDetail,
  KnowledgeDocument,
  KnowledgeSearchResult,
} from '../types'
import { Button, Card, ErrorText, Input, Loading, SectionTitle } from '../components/ui'
import {
  ChunkEditor,
  DocumentCard,
  DocumentHeader,
  EmptyState,
  PasteForm,
  PresetPicker,
  QuotaMeter,
  RechunkDialog,
  SearchResultCard,
  SearchSkeleton,
  SectionTree,
  SegmentModeControl,
  UploadDropzone,
} from '../components/knowledge'
import { queryTerms } from '../lib/queryTerms'

type Panel = 'upload' | 'paste' | null
type Tab = 'detail' | 'search'

export function KnowledgePage() {
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [panel, setPanel] = useState<Panel>(null)
  const [tab, setTab] = useState<Tab>('detail')
  const [query, setQuery] = useState('')
  const [scopeToSelected, setScopeToSelected] = useState(false)
  const [importMode, setImportMode] = useState<ChunkMode>('auto')
  const [importPreset, setImportPreset] = useState<ChunkPreset>('standard')
  const [rechunkOpen, setRechunkOpen] = useState(false)
  const [rechunkMode, setRechunkMode] = useState<ChunkMode>('auto')
  const [rechunkPreset, setRechunkPreset] = useState<ChunkPreset>('standard')

  const documentsQuery = useQuery({
    queryKey: ['knowledge', 'documents'],
    queryFn: () => api<KnowledgeDocument[]>('/api/knowledge/documents'),
  })
  const documents = documentsQuery.data ?? []

  const docParam = searchParams.get('doc')
  const selectedId = docParam ? Number(docParam) : (documents[0]?.id ?? null)
  const chunkParam = searchParams.get('chunk')
  const selectedChunk = chunkParam ? Number(chunkParam) : null
  const sectionParam = searchParams.get('section')
  const highlightSection = sectionParam ? Number(sectionParam) : null

  function select(id: number, options: { chunk?: number; section?: number } = {}) {
    const next = new URLSearchParams()
    next.set('doc', String(id))
    if (options.chunk !== undefined) next.set('chunk', String(options.chunk))
    if (options.section !== undefined) next.set('section', String(options.section))
    setSearchParams(next, { replace: true })
  }

  const detailQuery = useQuery({
    queryKey: ['knowledge', 'document', selectedId],
    queryFn: () => api<KnowledgeDetail>(`/api/knowledge/documents/${selectedId}`),
    enabled: selectedId !== null,
  })
  const detail = detailQuery.data

  function refreshDocuments() {
    void queryClient.invalidateQueries({ queryKey: ['knowledge'] })
  }

  /** Mode / preset the import request should carry; `auto` sends neither. */
  function importOptions() {
    if (importMode === 'auto') return {}
    return { chunk_mode: importMode, chunk_preset: importPreset }
  }

  const uploadMutation = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData()
      form.append('file', file)
      const options = importOptions()
      if (options.chunk_mode) form.append('chunk_mode', options.chunk_mode)
      if (options.chunk_preset) form.append('chunk_preset', options.chunk_preset)
      return apiUpload<KnowledgeDocument>('/api/knowledge/documents', form)
    },
    onSuccess: (document) => {
      refreshDocuments()
      setPanel(null)
      setTab('detail')
      select(document.id)
    },
  })

  const pasteMutation = useMutation({
    mutationFn: (body: { title: string; content: string }) =>
      api<KnowledgeDocument>('/api/knowledge/documents/text', {
        method: 'POST',
        body: JSON.stringify({ ...body, ...importOptions() }),
      }),
    onSuccess: (document) => {
      refreshDocuments()
      setPanel(null)
      setTab('detail')
      select(document.id)
    },
  })

  const deleteMutation = useMutation({
    mutationFn: (id: number) =>
      api(`/api/knowledge/documents/${id}`, { method: 'DELETE' }),
    onSuccess: () => {
      refreshDocuments()
      setSearchParams({}, { replace: true })
    },
  })

  const searchMutation = useMutation({
    mutationFn: (body: { query: string; document_ids?: number[] }) =>
      api<KnowledgeSearchResult>('/api/knowledge/search', {
        method: 'POST',
        body: JSON.stringify(body),
      }),
  })

  const editMutation = useMutation({
    mutationFn: (body: { chunkIndex: number; content: string }) =>
      api<KnowledgeDocument>(
        `/api/knowledge/documents/${detail?.id}/chunks/${body.chunkIndex}`,
        {
          method: 'PATCH',
          body: JSON.stringify({ content: body.content, revision: detail?.revision }),
        },
      ),
    onSuccess: () => refreshDocuments(),
  })

  const splitMutation = useMutation({
    mutationFn: (body: { chunkIndex: number; position: number }) =>
      api<KnowledgeDocument>(
        `/api/knowledge/documents/${detail?.id}/chunks/${body.chunkIndex}/split`,
        {
          method: 'POST',
          body: JSON.stringify({ position: body.position, revision: detail?.revision }),
        },
      ),
    onSuccess: () => refreshDocuments(),
  })

  const mergeMutation = useMutation({
    mutationFn: (body: { leftIndex: number; rightIndex: number }) =>
      api<KnowledgeDocument>(`/api/knowledge/documents/${detail?.id}/chunks/merge`, {
        method: 'POST',
        body: JSON.stringify({
          left_index: body.leftIndex,
          right_index: body.rightIndex,
          revision: detail?.revision,
        }),
      }),
    onSuccess: () => refreshDocuments(),
  })

  const rechunkMutation = useMutation({
    mutationFn: () =>
      api<KnowledgeDocument>(`/api/knowledge/documents/${detail?.id}/rechunk`, {
        method: 'POST',
        body: JSON.stringify({
          chunk_mode: rechunkMode,
          chunk_preset: rechunkMode === 'auto' ? null : rechunkPreset,
          confirm_discard_edits: true,
          revision: detail?.revision,
        }),
      }),
    onSuccess: () => {
      refreshDocuments()
      setRechunkOpen(false)
      select(detail?.id ?? 0)
    },
  })

  const writePending =
    editMutation.isPending ||
    splitMutation.isPending ||
    mergeMutation.isPending ||
    rechunkMutation.isPending
  const writeError =
    editMutation.error ??
    splitMutation.error ??
    mergeMutation.error ??
    rechunkMutation.error

  function openRechunk() {
    if (!detail) return
    setRechunkMode(detail.chunk_mode)
    setRechunkPreset(detail.chunk_preset ?? 'standard')
    rechunkMutation.reset()
    setRechunkOpen(true)
  }

  function submitSearch(event: FormEvent) {
    event.preventDefault()
    const text = query.trim()
    if (!text) return
    searchMutation.mutate(
      scopeToSelected && selectedId !== null
        ? { query: text, document_ids: [selectedId] }
        : { query: text },
    )
  }

  const totalChunks = documents.reduce((sum, item) => sum + item.chunk_count, 0)
  const hits = searchMutation.data?.hits ?? []
  const terms = queryTerms(searchMutation.data?.query ?? query)

  const chunks = detail?.chunks ?? []
  const activeIndex = selectedChunk ?? chunks[0]?.chunk_index ?? null
  const activeChunk = chunks.find((chunk) => chunk.chunk_index === activeIndex) ?? null
  const nextChunk = chunks.find((chunk) => chunk.chunk_index === activeIndex + 1)
  const canMerge =
    Boolean(nextChunk) && nextChunk?.section_index === activeChunk?.section_index

  return (
    <div className="mx-auto max-w-6xl space-y-4">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">知识库</h1>
          <p className="text-xs text-slate-500">
            导入讲义、笔记和错题整理，AI 对话会引用它们作答。
          </p>
          <div className="mt-1">
            <QuotaMeter documents={documents.length} chunks={totalChunks} />
          </div>
        </div>
        <div className="flex gap-2">
          <Button
            className="min-h-[44px]"
            onClick={() => setPanel(panel === 'upload' ? null : 'upload')}
          >
            上传文件
          </Button>
          <Button
            variant="ghost"
            className="min-h-[44px]"
            onClick={() => setPanel(panel === 'paste' ? null : 'paste')}
          >
            粘贴文本
          </Button>
        </div>
      </header>

      {panel !== null && (
        <Card className="space-y-4">
          <SectionTitle>{panel === 'upload' ? '上传文件' : '粘贴文本'}</SectionTitle>
          <SegmentModeControl
            value={importMode}
            onChange={setImportMode}
            disabled={uploadMutation.isPending || pasteMutation.isPending}
          />
          <PresetPicker
            value={importPreset}
            onChange={setImportPreset}
            disabled={
              importMode === 'auto' ||
              uploadMutation.isPending ||
              pasteMutation.isPending
            }
          />
          {panel === 'upload' ? (
            <UploadDropzone
              pending={uploadMutation.isPending}
              error={uploadMutation.error}
              onFile={(file) => uploadMutation.mutate(file)}
            />
          ) : (
            <PasteForm
              pending={pasteMutation.isPending}
              error={pasteMutation.error}
              onSubmit={(title, content) => pasteMutation.mutate({ title, content })}
            />
          )}
        </Card>
      )}

      <ErrorText error={documentsQuery.error} />
      {documentsQuery.isLoading && <Loading />}

      {!documentsQuery.isLoading && documents.length === 0 && (
        <EmptyState
          onUpload={() => setPanel('upload')}
          onPaste={() => setPanel('paste')}
        />
      )}

      {documents.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[280px_minmax(0,1fr)]">
          <Card className="max-h-[70vh] space-y-2 overflow-y-auto p-3">
            {documents.map((document) => (
              <DocumentCard
                key={document.id}
                document={document}
                selected={document.id === selectedId}
                onSelect={() => select(document.id)}
              />
            ))}
          </Card>

          <Card className="min-w-0">
            <div className="mb-3 flex gap-1 border-b border-slate-200/80">
              {(
                [
                  ['detail', '文档详情'],
                  ['search', '检索测试'],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  aria-selected={tab === value}
                  onClick={() => setTab(value)}
                  className={`-mb-px border-b-2 px-3 py-2 text-sm transition focus-visible:ring-2 focus-visible:ring-accent-border focus-visible:outline-none ${
                    tab === value
                      ? 'border-accent font-medium text-accent'
                      : 'border-transparent text-slate-500 hover:text-slate-700'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>

            {tab === 'detail' && (
              <>
                {detailQuery.isLoading && <Loading />}
                <ErrorText error={detailQuery.error} />
                {detail && (
                  <div className="space-y-4">
                    <DocumentHeader
                      document={detail}
                      deleting={deleteMutation.isPending}
                      onDelete={() => deleteMutation.mutate(detail.id)}
                      onRechunk={openRechunk}
                    />

                    <div className="grid gap-4 lg:grid-cols-[300px_minmax(0,1fr)]">
                      <SectionTree
                        sections={detail.sections}
                        chunks={detail.chunks}
                        selectedIndex={activeIndex}
                        highlightSection={highlightSection}
                        onSelect={(chunkIndex) => select(detail.id, { chunk: chunkIndex })}
                      />
                      {activeChunk ? (
                        <ChunkEditor
                          key={`${activeChunk.id}-${detail.revision}`}
                          chunk={activeChunk}
                          canMerge={canMerge}
                          pending={writePending}
                          error={writeError}
                          onSave={(body) =>
                            editMutation.mutate({
                              chunkIndex: activeChunk.chunk_index,
                              content: body,
                            })
                          }
                          onSplit={(position) =>
                            splitMutation.mutate({
                              chunkIndex: activeChunk.chunk_index,
                              position,
                            })
                          }
                          onMerge={() =>
                            mergeMutation.mutate({
                              leftIndex: activeChunk.chunk_index,
                              rightIndex: activeChunk.chunk_index + 1,
                            })
                          }
                        />
                      ) : (
                        <p className="rounded-lg bg-slate-50 px-3 py-6 text-center text-sm text-slate-500">
                          这篇文档没有分块。
                        </p>
                      )}
                    </div>
                  </div>
                )}
                <ErrorText error={deleteMutation.error} />
              </>
            )}

            {tab === 'search' && (
              <div className="space-y-3">
                <form className="flex gap-2" onSubmit={submitSearch}>
                  <Input
                    value={query}
                    placeholder="输入关键词，例如：现金流量表"
                    onChange={(event) => setQuery(event.target.value)}
                  />
                  <Button
                    type="submit"
                    className="min-h-[44px]"
                    disabled={query.trim() === '' || searchMutation.isPending}
                  >
                    {searchMutation.isPending ? '检索中…' : '检索'}
                  </Button>
                </form>

                <label className="flex items-center gap-2 text-xs text-slate-600">
                  <input
                    type="checkbox"
                    checked={scopeToSelected}
                    disabled={selectedId === null}
                    onChange={(event) => setScopeToSelected(event.target.checked)}
                    className="h-4 w-4 accent-[var(--color-accent)]"
                  />
                  只检索当前选中的文档
                </label>

                <ErrorText error={searchMutation.error} />
                {searchMutation.isPending && <SearchSkeleton />}

                {!searchMutation.isPending && searchMutation.data && (
                  <>
                    <p className="text-xs text-slate-500">命中 {hits.length} 个片段</p>
                    {hits.length === 0 ? (
                      <p className="rounded-lg bg-slate-50 px-3 py-6 text-center text-sm text-slate-500">
                        知识库里没有相关内容。
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {hits.map((hit) => (
                          <SearchResultCard
                            key={hit.chunk_id}
                            hit={hit}
                            terms={terms}
                            onOpen={() => {
                              select(hit.document_id, { chunk: hit.chunk_index })
                              setTab('detail')
                            }}
                          />
                        ))}
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </Card>
        </div>
      )}

      <RechunkDialog
        open={rechunkOpen}
        mode={rechunkMode}
        preset={rechunkPreset}
        manualEdits={Boolean(detail?.has_manual_edits)}
        pending={rechunkMutation.isPending}
        error={rechunkMutation.error}
        onModeChange={setRechunkMode}
        onPresetChange={setRechunkPreset}
        onConfirm={() => rechunkMutation.mutate()}
        onClose={() => setRechunkOpen(false)}
      />
    </div>
  )
}
