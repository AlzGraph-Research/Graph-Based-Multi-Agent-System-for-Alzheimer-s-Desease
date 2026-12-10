import { useLocation, useParams } from 'react-router'
import { PageHeader } from '@/components/PageHeader'
import { navEntry } from '@/layout/nav'

/** Stand-in page for routes whose content arrives in later tasks: shows its title in the shell. */
export function Placeholder({ title, eyebrow }: { title?: string; eyebrow?: string }) {
  const { pathname } = useLocation()
  const { discoveryId } = useParams()
  const entry = navEntry(pathname)
  const heading = title ?? (discoveryId ? 'Report' : entry?.label ?? 'Page not found')

  return (
    <article>
      <PageHeader eyebrow={eyebrow ?? (entry?.group || 'ALZGRAPH')} title={heading} />
      <p className="prose-serif text-ink-muted">
        {discoveryId ? <>Discovery <code className="font-sans text-sm">{discoveryId}</code>. </> : null}
        This page is being built.
      </p>
    </article>
  )
}
