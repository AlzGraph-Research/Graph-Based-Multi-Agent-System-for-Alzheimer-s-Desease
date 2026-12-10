import type { AgentName } from '@/api/types'

export interface NavItem {
  /** path below `/disease/<id>/` */
  sub: string
  label: string
  agent?: AgentName // collection pages show the agent's status glyph
}

export interface NavGroup {
  /** heading above the items; empty for the ungrouped first entry */
  title: string
  items: NavItem[]
}

/** The disease workspace's sidebar entries, in order. */
export const NAV: NavGroup[] = [
  { title: '', items: [{ sub: 'reports', label: 'Reports' }] },
  {
    title: 'COLLECTED DATA',
    items: [
      { sub: 'data/opentargets', label: 'Open Targets', agent: 'opentargets' },
      { sub: 'data/string', label: 'STRING', agent: 'string' },
      { sub: 'data/pathways', label: 'Pathways (Reactome + KEGG)', agent: 'pathways' },
      { sub: 'data/pubmed', label: 'PubMed', agent: 'pubmed' },
    ],
  },
  {
    title: 'EXPLORE',
    items: [
      { sub: 'graph', label: 'Knowledge graph' },
      { sub: 'ask', label: 'Ask the agents' },
    ],
  },
]

/** The group and label of a path (`/disease/<id>/<sub>`), for page headings. */
export function navEntry(path: string): { group: string; label: string } | null {
  const sub = path.replace(/^\/disease\/[^/]+\//, '')
  for (const g of NAV) {
    for (const i of g.items) {
      if (sub === i.sub || sub.startsWith(i.sub + '/')) return { group: g.title, label: i.label }
    }
  }
  return null
}
