import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** A link to an outside database, opened in a new tab. */
export function ExternalLink({ href, children, className }: {
  href: string
  children: ReactNode
  className?: string
}) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer"
       className={cn('text-primary underline-offset-2 hover:underline', className)}>
      {children}
    </a>
  )
}
