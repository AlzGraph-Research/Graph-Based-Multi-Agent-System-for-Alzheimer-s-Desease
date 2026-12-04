import { useEffect, useState } from 'react'
import type { Section } from '@/api/types'
import { cn } from '@/lib/utils'
import { sectionAnchor } from './anchors'

/** The report's contents: numbered section links, the section in view highlighted. */
export function Toc({ sections }: { sections: Section[] }) {
  const [active, setActive] = useState<string | null>(sections[0]?.id ?? null)

  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') return
    const seen = new Map<string, boolean>()
    const update = () => {
      // At the end of the page the last headings never reach the top band.
      const end = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2
      // Otherwise: the first section whose heading is in the top band of the screen.
      const pick = end ? sections[sections.length - 1]
                       : sections.find((s) => seen.get(sectionAnchor(s.id)))
      if (pick) setActive(pick.id)
    }
    const obs = new IntersectionObserver((entries) => {
      for (const e of entries) seen.set(e.target.id, e.isIntersecting)
      update()
    }, { rootMargin: '0px 0px -70% 0px' })
    for (const s of sections) {
      const el = document.getElementById(sectionAnchor(s.id))
      if (el) obs.observe(el)
    }
    const onScroll = () => update()
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => {
      obs.disconnect()
      window.removeEventListener('scroll', onScroll)
    }
  }, [sections])

  return (
    <nav aria-label="Contents" className="text-[0.8rem] leading-relaxed">
      <div className="mb-1.5 text-[0.68rem] font-medium tracking-[0.08em] text-ink-muted">CONTENTS</div>
      <ol>
        {sections.map((s) => (
          <li key={s.id}>
            <a href={`#${sectionAnchor(s.id)}`} aria-current={active === s.id ? 'location' : undefined}
               className={cn('-ml-2 block border-l-2 py-0.5 pl-2',
                             active === s.id ? 'border-primary font-semibold text-primary'
                                             : 'border-transparent text-ink-muted hover:text-ink')}>
              {s.number && <span className="inline-block w-4 tabular-nums">{s.number}</span>}
              {s.title}
            </a>
          </li>
        ))}
      </ol>
    </nav>
  )
}
