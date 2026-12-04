import { Fragment, type ReactNode } from 'react'
import type {
  Block, CardBlock, FigureBlock, LiteratureBlock, ReferencesBlock, TableBlock,
} from '@/api/types'
import { CytoGraph } from '@/components/CytoGraph'
import { ExternalLink } from '@/components/ExternalLink'
import { Figure } from '@/components/Figure'
import { GraphLegend } from '@/components/GraphLegend'
import { JournalTable, type Column } from '@/components/JournalTable'
import { fmt, pubmedUrl, RETRIEVED_LABEL } from '@/lib/format'
import { refAnchor } from './anchors'
import { citeSegments } from './citations'
import { PmidText } from './PmidText'

type Refs = Record<string, number>

/** The blocks of one report section (discovery/report.py). `refs` maps a PMID to its number in
 *  the References list; with `bullets`, paragraphs are shown as a list (the Limitations). */
export function Blocks({ blocks, refs, bullets = false }: {
  blocks: Block[]
  refs: Refs
  bullets?: boolean
}) {
  // Hypothesis cards are numbered in order within the section.
  const cardNumber = blocks.map((_, i) => blocks.slice(0, i + 1).filter((b) => b.type === 'card').length)
  const items = blocks.map((b, i) => {
    switch (b.type) {
      case 'paragraph': {
        const body = <Cited text={b.text} refs={refs} cites={b.cites} />
        return bullets ? <li key={i}>{body}</li>
                       : <p key={i} className="prose-serif mb-[0.9em]">{body}</p>
      }
      case 'note':
        return (
          <p key={i} className="my-4 border-l-2 border-rule bg-panel px-3 py-2 text-[0.84rem] text-ink">
            {b.text}
          </p>
        )
      case 'table': return <div key={i} className="my-6 overflow-x-auto"><Table b={b} /></div>
      case 'figure': return <ReportFigure key={i} b={b} />
      case 'card': {
        // The retrieved literature that follows a card belongs to it.
        const next = blocks[i + 1]
        return <Card key={i} b={b} n={cardNumber[i]}
                     literature={next?.type === 'literature' ? next : undefined} />
      }
      case 'literature':
        return blocks[i - 1]?.type === 'card' ? null
          : <div key={i} className="my-4 border border-rule px-5 py-3"><Literature b={b} /></div>
      case 'references': return <References key={i} b={b} />
      default: return null
    }
  })
  if (!bullets) return <>{items}</>
  // Consecutive paragraphs form one list; other blocks stay in place.
  const out: ReactNode[] = []
  let run: ReactNode[] = []
  const flush = () => {
    if (run.length) out.push(<ul key={`ul${out.length}`} className="prose-serif mb-4 list-disc space-y-1 pl-6">{run}</ul>)
    run = []
  }
  blocks.forEach((b, i) => {
    if (b.type === 'paragraph') run.push(items[i])
    else { flush(); out.push(items[i]) }
  })
  flush()
  return <>{out}</>
}

/** Text with its PMID mentions and `cites` as superscript links to the References. */
export function Cited({ text, refs, cites }: { text: string; refs: Refs; cites?: string[] }) {
  return (
    <>
      {citeSegments(text, refs, cites).map((s, i) => typeof s === 'string'
        ? <Fragment key={i}>{s}</Fragment>
        : (
          <sup key={i} className="cite">
            {s.refs.map((n, j) => (
              <Fragment key={n}>
                {j > 0 && ','}
                <a href={`#${refAnchor(n)}`} className="hover:underline">{n}</a>
              </Fragment>
            ))}
          </sup>
        ))}
    </>
  )
}

const NUMERIC = /^[-+]?\d[\d.,]*(e[-+]?\d+)?( ± [\d.]+)?$|^n\/a$/i

function Table({ b }: { b: TableBlock }) {
  type Row = TableBlock['rows'][number]
  const columns: Column<Row>[] = b.columns.map((label, c) => ({
    key: String(c),
    label,
    num: b.rows.length > 0 && b.rows.every((r) => r[c] === null || typeof r[c] === 'number'
                                                    || NUMERIC.test(String(r[c]))),
    render: (r) => {
      const v = r[c]
      if (typeof v === 'number') return fmt(v)
      if (v === null) return '–'
      // Identifiers such as R-HSA-8849932 stay on one line.
      return /\s/.test(v) ? v : <span className="whitespace-nowrap">{v}</span>
    },
  }))
  return <JournalTable number={b.number} caption={b.caption} columns={columns} rows={b.rows}
                       className="text-[0.78rem] [&_th]:whitespace-normal" />
}

function ReportFigure({ b }: { b: FigureBlock }) {
  const kinds = (['seed', 'novel', 'gene', 'pathway', 'disease'] as const)
    .filter((k) => b.graph.nodes.some((n) => n.data.kind === k))
  const centre = b.graph.nodes[0]?.data.id
  return (
    <Figure number={b.number} caption={b.caption}>
      <div className="mb-2"><GraphLegend kinds={kinds} edges /></div>
      <CytoGraph elements={b.graph} centre={centre} height={420} zoom={false}
                 label={`Figure ${b.number}: ${b.caption}`} />
    </Figure>
  )
}

/** One hypothesis card. With `linkPmids` (the chat), PMIDs are plain PubMed links instead of
 *  numbered superscripts, and `idPrefix` keeps the ids unique when several cards are on a page. */
export function Card({ b, n, literature, linkPmids = false, idPrefix = 'hypothesis' }: {
  b: CardBlock
  n: number
  literature?: LiteratureBlock
  linkPmids?: boolean
  idPrefix?: string
}) {
  const c = b.card
  const text = (t: string, cites?: string[]) => linkPmids
    ? <PmidText text={t} cites={cites} /> : <Cited text={t} refs={b.ref_numbers} cites={cites} />
  return (
    <section id={`${idPrefix}-${n}`} aria-labelledby={`${idPrefix}-${n}-gene`}
             className="hypothesis-card my-6 border border-rule bg-white">
      <header className="flex items-baseline gap-3 border-b border-rule bg-panel px-5 py-2.5">
        <span className="text-[0.68rem] font-medium tracking-[0.08em] text-ink-muted">HYPOTHESIS {n}</span>
        <h3 id={`${idPrefix}-${n}-gene`} className="font-serif text-[1.25rem] leading-tight font-semibold">
          {c.gene}
        </h3>
      </header>
      <div className="px-5 pt-3 pb-4">
        {c.chain.length > 0 && (
          <p className="text-[0.84rem]">
            <span className="text-ink-muted">Mechanism chain: </span>
            <b className="font-semibold">{c.chain.join(' → ')}</b>
          </p>
        )}
        <p className="prose-serif mt-2">{text(c.rationale)}</p>
        {c.graph_evidence.length > 0 && (
          <CardPart title="Graph evidence">
            <ul className="list-disc space-y-0.5 pl-5 text-[0.84rem]">
              {c.graph_evidence.map((e, i) => <li key={i}>{e}</li>)}
            </ul>
          </CardPart>
        )}
        {c.claims.length > 0 && (
          <CardPart title="Claims from the literature">
            <ol className="prose-serif list-decimal space-y-1 pl-5 text-[1rem]">
              {c.claims.map((cl, i) => (
                <li key={i}>{text(cl.text, cl.citations)}</li>
              ))}
            </ol>
          </CardPart>
        )}
        <CardPart title="Uncertainty">
          <p className="prose-serif text-[1rem] text-ink-muted"><i>{c.uncertainty}</i></p>
        </CardPart>
      </div>
      {literature && (
        <footer className="border-t border-dashed border-rule px-5 py-3"><Literature b={literature} /></footer>
      )}
    </section>
  )
}

function CardPart({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mt-3">
      <h4 className="mb-1 text-[0.68rem] font-medium tracking-[0.08em] text-ink-muted uppercase">{title}</h4>
      {children}
    </div>
  )
}

function Literature({ b }: { b: LiteratureBlock }) {
  return (
    <div className="text-[0.8rem]">
      <p className="caption mt-0 mb-1.5 italic">
        More papers on this gene — {b.label || RETRIEVED_LABEL}
      </p>
      <ul className="space-y-1">
        {b.papers.map((p) => (
          <li key={p.pmid} className="leading-snug">
            <ExternalLink href={pubmedUrl(p.pmid)}>{p.title ?? `PMID ${p.pmid}`}</ExternalLink>
            <span className="text-ink-muted"> {[p.journal, p.year].filter(Boolean).join(', ')}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

function References({ b }: { b: ReferencesBlock }) {
  if (b.items.length === 0) {
    return <p className="text-[0.84rem] text-ink-muted">No paper was cited: no hypothesis passed the Critic.</p>
  }
  return (
    <ol className="references space-y-2 text-[0.84rem]">
      {b.items.map((r) => (
        <li key={r.n} id={refAnchor(r.n)} className="grid scroll-mt-6 grid-cols-[2rem_1fr] target:bg-panel">
          <span className="text-right pr-2 font-semibold tabular-nums">{r.n}.</span>
          <span className="leading-snug">
            <span className="font-serif text-[0.95rem]">{r.title}</span>
            {r.journal && <i className="text-ink-muted"> {r.journal}.</i>}
            {r.year && <span className="text-ink-muted"> ({r.year}).</span>}{' '}
            <ExternalLink href={pubmedUrl(r.pmid)} className="whitespace-nowrap">PMID: {r.pmid}<span className="print:hidden"> ↗</span></ExternalLink>
          </span>
        </li>
      ))}
    </ol>
  )
}
