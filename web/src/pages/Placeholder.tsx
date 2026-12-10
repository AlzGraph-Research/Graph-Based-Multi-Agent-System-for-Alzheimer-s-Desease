import { Link } from 'react-router'
import { PageHeader } from '@/components/PageHeader'

/** The 404 page: shown for any address the app has no page for. */
export function Placeholder({ title, eyebrow }: { title?: string; eyebrow?: string }) {
  return (
    <article>
      <PageHeader eyebrow={eyebrow ?? 'ALZGRAPH'} title={title ?? 'Page not found'} />
      <p className="prose-serif text-ink-muted">
        There is no page at this address.{' '}
        <Link to="/" className="font-medium text-primary underline-offset-2 hover:underline">
          Search for a disease →
        </Link>
      </p>
    </article>
  )
}
