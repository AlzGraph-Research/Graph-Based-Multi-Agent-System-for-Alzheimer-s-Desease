import { describe, expect, it } from 'vitest'

import { pathwayLink, TRIGGER_LABEL, versionOrigin } from './format'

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

describe('versionOrigin', () => {
  it('tells the bundled snapshot from the startup KEGG collection', () => {
    expect(versionOrigin({ trigger: 'seed', parent: null })).toBe('Bundled snapshot')
    expect(versionOrigin({ trigger: 'seed', parent: 1 })).toBe('Startup KEGG collection')
    expect(versionOrigin({ trigger: 'auto', parent: 2 })).toBe(TRIGGER_LABEL.auto)
  })
})
