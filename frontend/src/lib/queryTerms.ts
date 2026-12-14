const SPLIT = /[\s,.;:!?，。；：！？、（）()【】[\]《》“”"']+/
const MAX_TERMS = 24

/**
 * Terms used to highlight search hits: each clause plus its 3-character
 * windows, mirroring the backend's query expansion so a question that is not
 * verbatim in the document still highlights what actually matched.
 */
export function queryTerms(query: string): string[] {
  const terms: string[] = []
  for (const clause of query.split(SPLIT).map((term) => term.trim()).filter(Boolean)) {
    const windows =
      clause.length > 3
        ? Array.from({ length: clause.length - 2 }, (_, index) => clause.slice(index, index + 3))
        : []
    for (const term of [clause, ...windows]) {
      if (!terms.includes(term)) terms.push(term)
      if (terms.length >= MAX_TERMS) return terms
    }
  }
  return terms
}
