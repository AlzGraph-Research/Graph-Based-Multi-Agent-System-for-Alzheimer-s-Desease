import type { ReactNode } from 'react'

/** A numbered figure: content with its "Figure N." caption below. */
export function Figure({ number, caption, children }: {
  number: number
  caption: ReactNode
  children: ReactNode
}) {
  return (
    <figure className="my-8">
      {children}
      <figcaption className="caption"><b>Figure {number}.</b> {caption}</figcaption>
    </figure>
  )
}
