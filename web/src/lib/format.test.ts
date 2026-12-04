import { describe, expect, it } from 'vitest'

import { pathwayLink } from './format'

describe('pathwayLink', () => {
  it('links Reactome and KEGG pathway ids to their source', () => {
    expect(pathwayLink('R-HSA-109582')).toEqual({
      href: 'https://reactome.org/content/detail/R-HSA-109582', source: 'Reactome' })
    expect(pathwayLink('hsa04010')).toEqual({
      href: 'https://www.kegg.jp/pathway/hsa04010', source: 'KEGG' })
  })

  it('gives no link for other ids', () => {
    expect(pathwayLink('MONDO_0004975')).toBeNull()
    expect(pathwayLink('hsa0401')).toBeNull()
  })
})
