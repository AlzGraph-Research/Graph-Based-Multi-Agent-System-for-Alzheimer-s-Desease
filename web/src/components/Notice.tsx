import type { ReactNode } from 'react'
import { cn } from '@/lib/utils'

/** A calm inline message: loading, an empty state, or an API error's detail. */
export function Notice({ tone = 'info', children, className }: {
  tone?: 'info' | 'error'
  children: ReactNode
  className?: string
}) {
  return (
    <p role={tone === 'error' ? 'alert' : 'status'}
       className={cn('border-l-2 bg-panel px-3 py-2 text-sm text-ink',
                     tone === 'error' ? 'border-destructive' : 'border-rule', className)}>
      {children}
    </p>
  )
}
