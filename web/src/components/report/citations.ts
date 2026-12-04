// Inline PMID mentions -> numbered superscripts, mirroring alzgraph.agents.writers.find_pmids.

/** A run of text, or a superscript group of reference numbers. */
export type Segment = string | { refs: number[] }

// "PMID: 1", "(PMID 1)", "PMIDs: 1, 2 and ..." (optionally wrapped in brackets), or bare
// 7-8 digit numbers in brackets: "(12345678)", "[1234567, 7654321]".
const MENTION = new RegExp(
  String.raw`([(\[]\s*)?(\bPMIDs?\s*:?\s*)(\d+(?:\s*[,;]\s*\d+)*)(\s*[)\]])?` +
  String.raw`|([(\[])\s*(\d{7,8}(?:\s*[,;]\s*\d{7,8})*)\s*([)\]])`,
  'gi')

const uniqueSorted = (ns: number[]) => [...new Set(ns)].sort((a, b) => a - b)

/**
 * Split `text` into text and superscript groups. Each mention of a PMID that has a reference
 * number becomes a superscript in place (with its brackets and the space before it removed);
 * PMIDs without a number stay as plain text. Then `cites` that were not mentioned inline are
 * appended as one superscript group, so no citation is shown twice.
 */
export function citeSegments(text: string, refs: Record<string, number>,
                             cites: string[] = []): Segment[] {
  const out: Segment[] = []
  const shown = new Set<string>()
  const pushText = (s: string) => {
    if (!s) return
    const last = out[out.length - 1]
    if (typeof last === 'string') out[out.length - 1] = last + s
    else out.push(s)
  }

  let at = 0
  for (const m of text.matchAll(MENTION)) {
    const prefixed = m[3] !== undefined
    const nums = (prefixed ? m[3] : m[6]).match(/\d+/g) ?? []
    const numbered = nums.filter((n) => refs[n] !== undefined)
    if (numbered.length === 0) continue // left in place as text

    const open = prefixed ? (m[1] ?? '') : m[5]
    const close = prefixed ? (m[4] ?? '') : m[7]
    const wrapped = open !== '' && close !== ''
    let before = text.slice(at, m.index)
    if (wrapped || !open) before = before.replace(/\s+$/, '')
    pushText(before)
    if (!wrapped) pushText(open) // a lone opening bracket belongs to the surrounding text
    out.push({ refs: uniqueSorted(numbered.map((n) => refs[n])) })
    numbered.forEach((n) => shown.add(n))

    const rest = nums.filter((n) => refs[n] === undefined)
    if (rest.length > 0) {
      const label = prefixed ? m[2] : ''
      pushText(` ${wrapped ? open.trim() : ''}${label}${rest.join(', ')}${wrapped ? close.trim() : ''}`)
    }
    if (!wrapped) pushText(close)
    at = m.index + m[0].length
  }
  pushText(text.slice(at))

  const extra = uniqueSorted(cites.filter((c) => !shown.has(c) && refs[c] !== undefined)
                                  .map((c) => refs[c]))
  if (extra.length > 0) out.push({ refs: extra })
  return out
}
