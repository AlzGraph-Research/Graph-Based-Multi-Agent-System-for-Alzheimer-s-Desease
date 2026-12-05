import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Block } from '@/api/types'
import { RETRIEVED_LABEL } from '@/lib/format'
import { Blocks } from './Blocks'
import { citeSegments } from './citations'

vi.mock('cytoscape', () => ({
  default: vi.fn(() => ({ on: vi.fn(), one: vi.fn(), destroy: vi.fn(),
                         layout: vi.fn(() => ({ run: vi.fn() })) })),
}))

afterEach(cleanup)

const refLinks = (c: HTMLElement) =>
  [...c.querySelectorAll('sup a')].map((a) => [a.getAttribute('href'), a.textContent])

describe('Blocks', () => {
  it('renders a paragraph cite as a superscript link to its reference', () => {
    const { container } = render(
      <Blocks blocks={[{ type: 'paragraph', text: 'A finding.', cites: ['123'] }]} refs={{ 123: 1 }} />)
    const link = screen.getByRole('link', { name: '1' })
    expect(link.getAttribute('href')).toBe('#ref-1')
    expect(link.closest('sup')).toBeTruthy()
    expect(container.querySelector('p.prose-serif')).toBeTruthy()
  })

  it('replaces an inline PMID mention in place and never cites it twice', () => {
    const { container } = render(
      <Blocks blocks={[{ type: 'paragraph', text: 'APP is cleaved (PMID: 123). More text.',
                         cites: ['123'] }]} refs={{ 123: 1 }} />)
    const p = container.querySelector('p')!
    expect(refLinks(p)).toEqual([['#ref-1', '1']])
    expect(p.textContent).toBe('APP is cleaved1. More text.')
  })

  it('keeps unnumbered PMID mentions as plain text', () => {
    const { container } = render(
      <Blocks blocks={[{ type: 'paragraph', text: 'Seen before (PMID 999).', cites: [] }]} refs={{}} />)
    expect(refLinks(container)).toEqual([])
    expect(container.textContent).toContain('(PMID 999)')
  })

  it('renders a card with chain, claims with superscripts and the uncertainty in italics', () => {
    const block: Block = {
      type: 'card',
      card: { gene: 'PRKACA', chain: ['APP', 'PRKACA', 'tau phosphorylation'],
              rationale: 'Close to APP.', graph_evidence: ['2 hops from APP'],
              claims: [{ text: 'PKA phosphorylates tau (PMID: 555).', citations: ['555', '777'] }],
              uncertainty: 'Only in vitro.' },
      ref_numbers: { 555: 2, 777: 3 },
    }
    const { container } = render(<Blocks blocks={[block]} refs={{ 555: 2, 777: 3 }} />)
    expect(screen.getByRole('heading', { name: /PRKACA/ })).toBeTruthy()
    expect(container.textContent).toContain('APP → PRKACA → tau phosphorylation')
    expect(refLinks(container)).toEqual([['#ref-2', '2'], ['#ref-3', '3']])
    expect(screen.getByText('Only in vitro.').closest('i, em')).toBeTruthy()
  })

  it('labels retrieved literature and gives it no superscript', () => {
    const { container } = render(<Blocks refs={{}} blocks={[{
      type: 'literature', label: RETRIEVED_LABEL,
      papers: [{ pmid: '42', title: 'A paper', year: 2020, journal: 'J' }] }]} />)
    expect(screen.getByText(new RegExp(RETRIEVED_LABEL.replace(/[()]/g, '\\$&')))).toBeTruthy()
    expect(refLinks(container)).toEqual([])
    expect(screen.getByRole('link', { name: 'A paper' }).getAttribute('href'))
      .toBe('https://pubmed.ncbi.nlm.nih.gov/42/')
  })

  it('renders tables with their number and references with anchors', () => {
    const { container } = render(<Blocks refs={{ 9: 1 }} blocks={[
      { type: 'table', number: 2, caption: 'Recovery.', columns: ['Method', 'AUROC'],
        rows: [['rwr', '0.810 ± 0.020']] },
      { type: 'references', items: [{ n: 1, pmid: '9', title: 'Ref title', year: 2019, journal: 'Nature' }] },
    ]} />)
    expect(container.querySelector('caption')!.textContent).toBe('Table 2. Recovery.')
    expect(container.querySelector('#ref-1')!.textContent).toContain('Ref title')
  })
})

describe('citeSegments', () => {
  const refs = { 11111111: 1, 22222222: 2 }

  it('turns numbered prefixed and bracketed mentions into one superscript group each', () => {
    expect(citeSegments('X (PMIDs: 11111111, 22222222) and Y [11111111].', refs)).toEqual(
      ['X', { refs: [1, 2] }, ' and Y', { refs: [1] }, '.'])
  })

  it('keeps an unnumbered number of a mixed mention as text', () => {
    expect(citeSegments('X (PMID: 11111111, 3).', refs)).toEqual(
      ['X', { refs: [1] }, ' (PMID: 3).'])
  })

  it('appends only the cites that had no inline mention', () => {
    expect(citeSegments('X (PMID: 11111111).', refs, ['11111111', '22222222', '404'])).toEqual(
      ['X', { refs: [1] }, '.', { refs: [2] }])
  })

  it('leaves text without numbered PMIDs alone', () => {
    expect(citeSegments('Calcium [Ca2+] rises (PMID 5).', refs)).toEqual(
      ['Calcium [Ca2+] rises (PMID 5).'])
  })
})
