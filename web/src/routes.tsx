import { Outlet, type RouteObject } from 'react-router'
import { DiseaseShell } from '@/layout/DiseaseShell'
import { PublicShell } from '@/layout/PublicShell'
import { Discover } from '@/pages/Discover'
import { Guide } from '@/pages/Guide'
import { Landing } from '@/pages/Landing'
import { LazyAgentPage, LazyAgentsPage, LazyAsk, LazyGraphPage, LazyReport } from '@/pages/lazy'
import { Placeholder } from '@/pages/Placeholder'
import { Reports } from '@/pages/Reports'
import { DiseaseIndex } from '@/routes/DiseaseIndex'
import { LegacyRedirect, LegacyReportRedirect } from '@/routes/legacy'
import { RunProvider } from '@/state/run'

const notFound = <Placeholder eyebrow="404" title="Page not found" />

export const routes: RouteObject[] = [
  {
    element: <RunProvider><Outlet /></RunProvider>,
    children: [
      {
        element: <PublicShell />,
        children: [
          { index: true, element: <Landing /> },
          { path: 'guide', element: <Guide /> },
          // links from before the disease-first navigation
          { path: 'collect/:agent', element: <LegacyRedirect sub="data" /> },
          { path: 'graph', element: <LegacyRedirect sub="graph" /> },
          { path: 'reports', element: <LegacyRedirect sub="reports" /> },
          { path: 'reports/:discoveryId', element: <LegacyReportRedirect /> },
          { path: 'ask', element: <LegacyRedirect sub="ask" /> },
          { path: 'discover', element: <LegacyRedirect sub="discover" /> },
          { path: '*', element: notFound },
        ],
      },
      {
        path: 'disease/:diseaseId',
        element: <DiseaseShell />,
        children: [
          { index: true, element: <DiseaseIndex /> },
          { path: 'discover', element: <Discover /> },
          { path: 'reports', element: <Reports /> },
          { path: 'reports/:discoveryId', element: <LazyReport /> },
          { path: 'data/:agent', element: <LazyAgentPage /> },
          { path: 'graph', element: <LazyGraphPage /> },
          { path: 'agents', element: <LazyAgentsPage /> },
          { path: 'ask', element: <LazyAsk /> },
          { path: '*', element: notFound },
        ],
      },
    ],
  },
]
