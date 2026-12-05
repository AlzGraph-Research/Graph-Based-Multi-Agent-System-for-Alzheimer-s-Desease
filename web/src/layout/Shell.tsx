import { Outlet } from 'react-router'
import { useRun } from '@/state/run'
import { Sidebar } from './Sidebar'

/** App frame: a 260px workflow sidebar on the panel colour, content up to 960px wide. */
export function Shell() {
  const { error } = useRun()
  return (
    <div className="flex min-h-screen bg-background text-ink">
      <aside className="app-sidebar sticky top-0 h-screen w-[260px] shrink-0 overflow-y-auto border-r border-rule bg-panel">
        <Sidebar />
      </aside>
      <main className="min-w-0 flex-1">
        <div className="mx-auto max-w-[960px] px-10 pt-10 pb-16">
          {error && (
            <p role="alert" className="mb-6 border-l-2 border-destructive bg-panel px-3 py-2 text-sm">
              The server could not list the runs ({error}).
            </p>
          )}
          <Outlet />
        </div>
      </main>
    </div>
  )
}
