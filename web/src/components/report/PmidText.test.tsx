import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { PmidText } from './PmidText'

afterEach(cleanup)

describe('PmidText', () => {
  it('links PMIDs to PubMed safely and never renders HTML from the text', () => {
    const { container } = render(
      <PmidText text={'Shown in <b>mice</b> (PMIDs: 111, 222).'} cites={['222', '333']} />)
    const links = screen.getAllByRole('link')
    expect(links.map((a) => a.getAttribute('href'))).toEqual([
      'https://pubmed.ncbi.nlm.nih.gov/111/', 'https://pubmed.ncbi.nlm.nih.gov/222/',
      'https://pubmed.ncbi.nlm.nih.gov/333/'])
    expect(links.every((a) => a.getAttribute('rel') === 'noopener noreferrer')).toBe(true)
    expect(container.querySelector('b')).toBeNull()
    expect(container.textContent).toContain('<b>mice</b>')
  })
})
