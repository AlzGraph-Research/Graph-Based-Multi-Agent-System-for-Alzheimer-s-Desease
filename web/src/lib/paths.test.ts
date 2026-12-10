import { describe, expect, it } from 'vitest'
import { diseasePath } from './paths'

describe('diseasePath', () => {
  it('defaults to the reports page', () => {
    expect(diseasePath('MONDO_0004975')).toBe('/disease/MONDO_0004975/reports')
  })
  it('appends the version', () => {
    expect(diseasePath('MONDO_0004975', 'data/string', 2)).toBe('/disease/MONDO_0004975/data/string?v=2')
  })
  it('encodes the disease id', () => {
    expect(diseasePath('Orphanet 123/x', 'graph')).toBe('/disease/Orphanet%20123%2Fx/graph')
  })
  it('has no trailing slash for an empty sub', () => {
    expect(diseasePath('D1', '')).toBe('/disease/D1')
  })
})
