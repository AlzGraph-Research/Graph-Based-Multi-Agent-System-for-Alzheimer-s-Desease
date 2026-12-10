import { Link, Outlet } from 'react-router'
import { IN_SILICO_LINE } from '@/lib/format'

/** Chrome for the pages outside a disease: landing and guide. */
export function PublicShell() {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex items-center justify-between gap-4 border-b border-rule px-4 py-1.5 sm:px-8">
        <Link to="/" className="inline-flex min-h-11 items-center font-serif text-[1.25rem] font-semibold tracking-[-0.01em] text-ink">
          AlzGraph
        </Link>
        <Link to="/guide"
              className="inline-flex min-h-11 items-center text-[0.88rem] text-primary underline-offset-2 hover:underline">
          About &amp; how to use →
        </Link>
      </header>
      <main className="mx-auto w-full max-w-[60rem] flex-1 px-5 py-10 sm:px-8">
        <Outlet />
      </main>
      <footer className="border-t border-rule px-4 py-5 sm:px-8">
        <p className="caption mx-auto max-w-[60rem] italic">{IN_SILICO_LINE}</p>
      </footer>
    </div>
  )
}
