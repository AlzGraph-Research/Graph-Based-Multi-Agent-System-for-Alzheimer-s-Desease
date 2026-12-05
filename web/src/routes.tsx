import type { RouteObject } from 'react-router'
import { Shell } from '@/layout/Shell'
import { Discover } from '@/pages/Discover'
import { Guide } from '@/pages/Guide'
import { Home } from '@/pages/Home'
import { LazyAgentPage, LazyAsk, LazyGraphPage, LazyReport } from '@/pages/lazy'
import { Placeholder } from '@/pages/Placeholder'
import { Reports } from '@/pages/Reports'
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
      { path: 'guide', element: <Guide /> },
      { path: 'discover', element: <Discover /> },
      { path: 'reports', element: <Reports /> },
      { path: 'reports/:discoveryId', element: <LazyReport /> },
      { path: 'ask', element: <LazyAsk /> },
      { path: '*', element: <Placeholder eyebrow="404" title="Page not found" /> },
    ],
  },
]
