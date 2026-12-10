import { Link, Outlet } from 'react-router'
import { IN_SILICO_LINE } from '@/lib/format'

/** Chrome for the pages outside a disease: landing and guide. */
export function PublicShell() {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex items-center justify-between border-b border-rule px-6 py-3">
        <Link to="/" className="font-serif text-[1.2rem] font-semibold text-ink">AlzGraph</Link>
        <Link to="/guide" className="text-[0.88rem] text-primary underline-offset-2 hover:underline">
          About &amp; how to use →
        </Link>
      </header>
      <main className="mx-auto w-full max-w-[60rem] flex-1 px-6 py-10">
        <Outlet />
      </main>
      <footer className="border-t border-rule px-6 py-4">
        <p className="caption italic">{IN_SILICO_LINE}</p>
      </footer>
    </div>
  )
}
