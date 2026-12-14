import { useNavigate } from 'react-router-dom'
import type { Citation } from '../types'

/**
 * Sources a reply was grounded on. Parent-child documents cite a whole
 * section, every other mode cites a single chunk; each chip deep-links to
 * the matching view in the knowledge base.
 */
export function CitationList({ citations }: { citations: Citation[] }) {
  const navigate = useNavigate()

  if (citations.length === 0) return null

  return (
    <div className="mt-1.5 flex flex-wrap gap-1.5">
      {citations.map((citation) => {
        const isSection = citation.section_index !== null
        const key = isSection
          ? `${citation.document_id}-section-${citation.section_index}`
          : `${citation.document_id}-chunk-${citation.chunk_index}`
        const label = isSection
          ? `📄 ${citation.title} › ${citation.section_heading || '（无标题段落）'}`
          : `📄 ${citation.title} · 片段 #${citation.chunk_index}`
        const target = isSection
          ? `/knowledge?doc=${citation.document_id}&section=${citation.section_index}`
          : `/knowledge?doc=${citation.document_id}&chunk=${citation.chunk_index}`

        return (
          <button
            key={key}
            type="button"
            onClick={() => navigate(target)}
            className="max-w-full truncate rounded-full border border-accent-border bg-accent-soft px-2.5 py-0.5 text-[11px] text-accent transition active:scale-[0.98] hover:bg-accent hover:text-white focus-visible:ring-2 focus-visible:ring-accent-border focus-visible:outline-none"
          >
            {label}
          </button>
        )
      })}
    </div>
  )
}
