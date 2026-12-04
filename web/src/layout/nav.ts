import type { AgentName } from '@/api/types'

export interface NavItem {
  to: string
  label: string
  agent?: AgentName // collection pages show the agent's status glyph
}

export interface NavGroup {
  title: string
  items: NavItem[]
}

/** The research workflow, in order: the sidebar's four groups. */
export const NAV: NavGroup[] = [
  {
    title: '1 · COLLECT',
    items: [
      { to: '/collect/opentargets', label: 'Open Targets', agent: 'opentargets' },
      { to: '/collect/string', label: 'STRING', agent: 'string' },
      { to: '/collect/pathways', label: 'Pathways (Reactome + KEGG)', agent: 'pathways' },
      { to: '/collect/pubmed', label: 'PubMed', agent: 'pubmed' },
    ],
  },
  { title: '2 · GRAPH', items: [{ to: '/graph', label: 'Knowledge graph' }] },
  { title: '3 · DISCOVER', items: [{ to: '/discover', label: 'New pathways' }] },
  {
    title: '4 · RESULTS',
    items: [
      { to: '/reports', label: 'Reports & evaluation' },
      { to: '/ask', label: 'Ask the agents' },
    ],
  },
]

/** The group and label of a path, for page headings. */
export function navEntry(path: string): { group: string; label: string } | null {
  for (const g of NAV) {
    for (const i of g.items) {
      if (path === i.to || path.startsWith(i.to + '/')) return { group: g.title, label: i.label }
    }
  }
  return null
}
