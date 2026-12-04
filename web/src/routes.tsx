import type { RouteObject } from 'react-router'
import { Shell } from '@/layout/Shell'
import { Placeholder } from '@/pages/Placeholder'
import { RunProvider } from '@/state/run'

export const routes: RouteObject[] = [
  {
    element: (
      <RunProvider>
        <Shell />
      </RunProvider>
    ),
    children: [
      { index: true, element: <Placeholder eyebrow="HOME" title="Disease mechanisms from a knowledge graph" /> },
      { path: 'collect/:agent', element: <Placeholder /> },
      { path: 'graph', element: <Placeholder /> },
      { path: 'discover', element: <Placeholder /> },
      { path: 'reports', element: <Placeholder /> },
      { path: 'reports/:discoveryId', element: <Placeholder /> },
      { path: 'ask', element: <Placeholder /> },
      { path: '*', element: <Placeholder eyebrow="404" title="Page not found" /> },
    ],
  },
]
