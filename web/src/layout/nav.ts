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
      { sub: 'agents', label: 'Agent network' },
      { sub: 'ask', label: 'Ask the agents' },
    ],
  },
]
