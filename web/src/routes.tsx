import type { RouteObject } from 'react-router'
import { Shell } from '@/layout/Shell'
import { Home } from '@/pages/Home'
import { LazyAgentPage, LazyGraphPage } from '@/pages/lazy'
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
      { index: true, element: <Home /> },
      { path: 'collect/:agent', element: <LazyAgentPage /> },
      { path: 'graph', element: <LazyGraphPage /> },
      { path: 'discover', element: <Placeholder /> },
      { path: 'reports', element: <Placeholder /> },
      { path: 'reports/:discoveryId', element: <Placeholder /> },
      { path: 'ask', element: <Placeholder /> },
      { path: '*', element: <Placeholder eyebrow="404" title="Page not found" /> },
    ],
  },
]
