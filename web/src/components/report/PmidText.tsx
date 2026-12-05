import { Fragment } from 'react'
import { ExternalLink } from '@/components/ExternalLink'
import { pubmedUrl } from '@/lib/format'

const MENTION = /\b(PMIDs?\s*:?\s*)(\d+(?:\s*[,;]\s*\d+)*)/gi

/** Text whose PMID mentions are links to PubMed. Only text nodes are produced, never HTML.
 *  `cites` that the text does not mention are appended as links. */
export function PmidText({ text, cites = [] }: { text: string; cites?: string[] }) {
  const parts: (string | { label: string; pmid: string } | { sep: string })[] = []
  const shown = new Set<string>()
  let at = 0
  for (const m of text.matchAll(MENTION)) {
    parts.push(text.slice(at, m.index))
    parts.push(m[1])
    for (const piece of m[2].split(/(\s*[,;]\s*)/)) {
      if (/^\d+$/.test(piece)) {
        shown.add(piece)
        parts.push({ label: piece, pmid: piece })
      } else parts.push(piece)
    }
    at = m.index + m[0].length
  }
  parts.push(text.slice(at))
  const extra = cites.filter((c) => !shown.has(c))
  return (
    <>
      {parts.map((p, i) => typeof p === 'string' ? <Fragment key={i}>{p}</Fragment>
        : 'pmid' in p ? <ExternalLink key={i} href={pubmedUrl(p.pmid)}>{p.label}</ExternalLink>
        : null)}
      {extra.length > 0 && (
        <> (PMID: {extra.map((c, i) => (
          <Fragment key={c}>{i > 0 && ', '}<ExternalLink href={pubmedUrl(c)}>{c}</ExternalLink></Fragment>
        ))})</>
      )}
    </>
  )
}
