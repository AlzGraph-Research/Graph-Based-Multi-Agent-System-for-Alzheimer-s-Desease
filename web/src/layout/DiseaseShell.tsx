import { Link, Outlet } from 'react-router'
import { Notice } from '@/components/Notice'
import { useRun } from '@/state/run'
import { Sidebar } from './Sidebar'

/** Frame of a disease workspace: a 260px sidebar on the panel colour, content up to 960px wide.
 *  A disease that is not in the runs gets a notice instead of its pages, so they make no calls. */
export function DiseaseShell() {
  const { runs, diseaseId, loading, error } = useRun()
  const unknown = !loading && !error && !runs.some((r) => r.disease_id === diseaseId)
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
          {loading ? (
            <Notice>Loading…</Notice>
          ) : unknown ? (
            <div className="border-l-2 border-rule bg-panel px-4 py-3 text-[0.9rem]">
              <p>This disease has not been studied yet.</p>
              <Link to="/" className="mt-1 inline-block text-primary underline-offset-2 hover:underline">
                Search for it →
              </Link>
            </div>
          ) : (
            <Outlet />
          )}
        </div>
      </main>
    </div>
  )
}
