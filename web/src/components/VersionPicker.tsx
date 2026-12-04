import type { VersionMeta } from '@/api/types'
import { RUN_GLYPH, SETTING_LABEL, settingValue, TRIGGER_LABEL } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useRun } from '@/state/run'

/** "Partners per seed 10 → 25" for each setting a version changed from its parent. */
function changedLines(changed: VersionMeta['changed']): string[] {
  return Object.entries(changed ?? {}).map(([k, [from, to]]) =>
    `${SETTING_LABEL[k] ?? k} ${settingValue(from)} → ${settingValue(to)}`)
}

/** The selected disease's data versions, newest first: how each came about, what it changed
 *  and its status. Picking one sets `v` in the URL. */
export function VersionPicker() {
  const { runs, diseaseId, version, setRun, live } = useRun()
  const run = runs.find((r) => r.disease_id === diseaseId)
  if (!run) return null
  const versions = [...run.versions].reverse()

  return (
    <div className="mb-5">
      <div id="versions-label" className="mb-1 text-[0.68rem] tracking-[0.08em] text-ink-muted">
        DATA VERSION
      </div>
      <ul aria-labelledby="versions-label" className="max-h-56 overflow-y-auto rounded-sm border border-rule bg-white">
        {versions.map((m) => {
          const selected = m.version === version
          // the selected version's live events are newer than the listed meta
          const status = selected && live ? live.status : m.status
          const g = RUN_GLYPH[status] ?? RUN_GLYPH.queued
          const lines = changedLines(m.changed)
          return (
            <li key={m.version} className="border-b border-rule last:border-b-0">
              <button type="button" aria-current={selected ? 'true' : undefined}
                      onClick={() => setRun(run.disease_id, m.version)}
                      className={cn('flex w-full flex-col items-start px-2 py-1.5 text-left text-[0.78rem] hover:bg-accent',
                                    selected && 'bg-panel')}>
                <span className="flex w-full items-baseline gap-1.5">
                  <span className={cn('font-semibold', selected ? 'text-primary' : 'text-ink')}>v{m.version}</span>
                  <span className="text-ink-muted">{TRIGGER_LABEL[m.trigger] ?? m.trigger}</span>
                  {run.default_version === m.version && (
                    <span className="text-[0.68rem] text-ink-muted">· latest</span>
                  )}
                  <span className={cn('ml-auto leading-none', g.className)} title={g.label}>
                    <span aria-hidden="true">{g.glyph}</span>
                    <span className="sr-only"> ({g.label})</span>
                  </span>
                </span>
                {lines.map((l) => (
                  <span key={l} className="text-[0.72rem] leading-snug text-ink-muted">{l}</span>
                ))}
              </button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}
