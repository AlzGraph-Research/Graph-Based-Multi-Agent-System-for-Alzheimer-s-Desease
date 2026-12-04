import { useLocation, useParams } from 'react-router'
import { navEntry } from '@/layout/nav'
import { useRun } from '@/state/run'

/** Stand-in page for routes whose content arrives in later tasks: shows its title in the shell. */
export function Placeholder({ title, eyebrow }: { title?: string; eyebrow?: string }) {
  const { pathname } = useLocation()
  const { discoveryId } = useParams()
  const { meta } = useRun()
  const entry = navEntry(pathname)
  const heading = title ?? (discoveryId ? 'Report' : entry?.label ?? 'Page not found')

  return (
    <article>
      <div className="text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">
        {eyebrow ?? entry?.group ?? 'ALZGRAPH'}
        {meta && <> · {meta.disease_name.toUpperCase()} v{meta.version}</>}
      </div>
      <h1 className="mt-1 mb-4 font-serif text-[1.9rem] leading-tight font-semibold">{heading}</h1>
      <p className="prose-serif text-ink-muted">
        {discoveryId ? <>Discovery <code className="font-sans text-sm">{discoveryId}</code>. </> : null}
        This page is being built.
      </p>
    </article>
  )
}
