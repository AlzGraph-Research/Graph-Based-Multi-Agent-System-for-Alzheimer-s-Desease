import { useRun } from '@/state/run'

/** Small-caps eyebrow (workflow step · disease and version) above a serif page title. */
export function PageHeader({ eyebrow, title }: { eyebrow: string; title: string }) {
  const { meta } = useRun()
  return (
    <header className="mb-5">
      <div className="text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">
        {eyebrow}
        {meta && <> · {meta.disease_name.toUpperCase()} v{meta.version}</>}
      </div>
      <h1 className="mt-1 font-serif text-[1.9rem] leading-tight font-semibold">{title}</h1>
    </header>
  )
}
