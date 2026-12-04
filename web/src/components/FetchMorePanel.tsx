import { useState, type FormEvent, type ReactNode } from 'react'
import { api, ApiError } from '@/api/client'
import {
  AGENTS, type AgentName, type SettingsSchema, type TargetedSearchReply, type VersionMeta,
} from '@/api/types'
import { errorText, useApi } from '@/api/useApi'
import { Notice } from '@/components/Notice'
import { RunProgress, VersionTrace } from '@/components/RunProgress'
import { SETTING_LABEL, TRIGGER_LABEL } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useRun } from '@/state/run'

const REFRESH = 'refresh'
const LIVE: VersionMeta['status'][] = ['queued', 'running']

const AGENT_LABEL: Record<AgentName, string> = {
  opentargets: 'Open Targets', string: 'STRING', pathways: 'pathways', pubmed: 'PubMed counts',
}

/** What a rerun step is called in the panel's sentence; null steps are not named. */
const STEP_LABEL: Record<string, string | null> = {
  ...AGENT_LABEL, graph: 'the ranking', ranking: 'the ranking', evaluation: 'the ranking',
  evidence: 'the evidence papers', snapshot: null,
}

const AGENT_NAME: Record<AgentName, string> = {
  opentargets: 'Open Targets', string: 'STRING', pathways: 'Pathways', pubmed: 'PubMed',
}

/** "a", "a and b", "a, b and c" */
function list(items: string[]): string {
  return items.length <= 1 ? items.join('')
    : `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}`
}

/** "This will rerun STRING, pathways, PubMed counts, the ranking and the evidence papers;
 *  the Open Targets data is reused." from the steps the agent's fetch-more reruns
 *  (rerun_plan); several sources read "the Open Targets and STRING data are reused". */
function rerunSentence(reruns: string[]): string {
  const named = [...new Set(reruns.map((s) => STEP_LABEL[s]).filter((s): s is string => !!s))]
  const reused = AGENTS.filter((a) => !reruns.includes(a)).map((a) => AGENT_LABEL[a])
  return `This will rerun ${list(named)}` +
    (reused.length ? `; the ${list(reused)} data ${reused.length > 1 ? 'are' : 'is'} reused.` : '.')
}

type Values = Record<string, number | boolean | string>

function initial(fields: string[], schema: SettingsSchema, settings: Record<string, unknown>): Values {
  const out: Values = {}
  for (const f of fields) {
    const v = f === REFRESH ? false : settings[f] ?? schema.defaults[f]
    out[f] = typeof v === 'boolean' ? v : typeof v === 'number' ? String(v) : ''
  }
  return out
}

/** The number in a field, or an error text when it is not a valid value in range. */
function parse(f: string, raw: string, schema: SettingsSchema): number | string {
  const r = schema.ranges[f]
  const n = Number(raw)
  const ok = raw.trim() !== '' && Number.isFinite(n) && (r.type === 'float' || Number.isInteger(n))
  if (!ok || n < r.min || n > r.max) {
    return `${SETTING_LABEL[f] ?? f} must be ${r.type === 'int' ? 'a whole number ' : ''}between ${r.min} and ${r.max}.`
  }
  return n
}

interface Message {
  tone: 'info' | 'error'
  text: string
}

/** "Ask this agent to fetch more" on an agent page: the agent's settings, prefilled from the
 *  selected version; submitting starts a new version that reruns only what the change affects
 *  and follows it live. The PubMed panel can also search papers for one gene. */
export function FetchMorePanel({ agent, onChanged }: {
  agent: AgentName
  /** called after papers were added to the version (PubMed gene search) */
  onChanged?: () => void
}) {
  const run = useRun()
  const { data: schema, error: schemaError } = useApi<SettingsSchema>('/settings/schema')
  const { meta, live } = run

  const heading = (
    <h2 id="fetch-more" className="font-serif text-[1.25rem] font-semibold">
      Ask the {AGENT_NAME[agent]} agent to fetch more
    </h2>
  )
  const frame = (children: ReactNode) => (
    <section aria-labelledby="fetch-more" className="mt-10 max-w-[44rem] border-t border-rule pt-6">
      {heading}
      {children}
    </section>
  )

  // The selected version is collecting (e.g. the one this panel just started): follow it.
  if (meta && LIVE.includes(meta.status)) {
    return frame(
      <>
        <p className="mt-1 mb-4 text-[0.88rem] text-ink-muted">
          {meta.disease_name} v{meta.version} is collecting
          {meta.trigger !== 'user' ? ` (${TRIGGER_LABEL[meta.trigger] ?? meta.trigger})` : ''}.
          The results appear on this page when it has finished.
        </p>
        <RunProgress events={live?.events ?? []} status={live?.status ?? meta.status}
                     diseaseId={meta.disease_id} version={meta.version} />
      </>,
    )
  }
  if (schemaError) {
    return frame(<Notice className="mt-3">The fetch-more settings could not be loaded ({schemaError}).</Notice>)
  }
  if (!schema || !meta) return null
  return frame(
    <>
      {/* how this version ended: the Orchestrator's automatic round, if it had one */}
      <VersionTrace key={`${meta.disease_id}|${meta.version}`} diseaseId={meta.disease_id}
                    version={meta.version} />
      <Form key={`${meta.disease_id}|${meta.version}`} agent={agent} schema={schema}
            meta={meta} onChanged={onChanged} />
    </>,
  )
}

function Form({ agent, schema, meta, onChanged }: {
  agent: AgentName
  schema: SettingsSchema
  meta: VersionMeta
  onChanged?: () => void
}) {
  const run = useRun()
  const fields = schema.fetch_more[agent] ?? []
  const [values, setValues] = useState<Values>(() => initial(fields, schema, meta.settings))
  const [sending, setSending] = useState(false)
  const [message, setMessage] = useState<Message | null>(null)

  const summary = run.runs.find((r) => r.disease_id === meta.disease_id)
  const active = [...(summary?.versions ?? [])].reverse().find((m) => LIVE.includes(m.status))
  const latest = summary?.default_version ?? null
  let blocked: ReactNode = null
  if (active) {
    blocked = <>v{active.version} is still collecting
      {active.trigger === 'auto' ? ' (the Orchestrator’s automatic follow-up)' : ''}. Fetch more
      opens again when it has finished.{' '}
      <LinkButton onClick={() => run.setRun(active.disease_id, active.version)}>
        Follow v{active.version}
      </LinkButton></>
  } else if (latest === null) {
    blocked = <>This disease has no finished version to build on yet.</>
  } else if (meta.status !== 'done' || latest !== meta.version) {
    blocked = <>Fetch more builds on the latest finished version, v{latest}.{' '}
      <LinkButton onClick={() => run.setRun(meta.disease_id, latest)}>Select v{latest}</LinkButton></>
  }
  const disabled = blocked !== null || sending

  const numbers = fields.filter((f) => schema.ranges[f])
  const switches = fields.filter((f) => !schema.ranges[f])
  const problems = numbers.map((f) => parse(f, String(values[f]), schema))
    .filter((p): p is string => typeof p === 'string')

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (disabled || problems.length) return
    const params: Record<string, number | boolean> = {}
    for (const f of numbers) params[f] = parse(f, String(values[f]), schema) as number
    for (const f of switches) params[f] = values[f] as boolean
    setSending(true)
    setMessage(null)
    try {
      const created = await api.post<VersionMeta>(
        `/runs/${encodeURIComponent(meta.disease_id)}/fetch-more`, { agent, params })
      await run.refresh()
      run.setRun(created.disease_id, created.version)
    } catch (err) {
      const calm = err instanceof ApiError && [400, 409, 429].includes(err.status)
      setMessage({ tone: calm ? 'info' : 'error',
                   text: calm ? errorText(err) : `The fetch-more could not start (${errorText(err)}).` })
    } finally {
      setSending(false)
    }
  }

  const input = 'h-9 w-28 rounded-sm border border-input bg-white px-2 tabular-nums outline-none focus:border-primary disabled:opacity-60'
  return (
    <>
      <p className="mt-1 text-[0.88rem] text-ink-muted">
        Change the agent’s settings to collect more data as a new version; v{meta.version} stays
        as it is. {rerunSentence(schema.reruns[agent] ?? [])}
      </p>
      {blocked && <Notice className="mt-3">{blocked}</Notice>}
      <form onSubmit={(e) => void submit(e)} className="mt-4" aria-label="Fetch more">
        <div className="flex flex-wrap gap-x-6 gap-y-3 text-[0.88rem]">
          {numbers.map((f) => {
            const r = schema.ranges[f]
            const id = `fm-${agent}-${f}`
            return (
              <div key={f} className="flex flex-col gap-1">
                <label htmlFor={id} className="font-medium">{SETTING_LABEL[f] ?? f}</label>
                <input id={id} type="number" min={r.min} max={r.max}
                       step={r.type === 'int' ? 1 : 0.05} value={String(values[f])} disabled={disabled}
                       onChange={(e) => setValues({ ...values, [f]: e.target.value })} className={input} />
                <span className="text-[0.75rem] text-ink-muted">{r.min}–{r.max}</span>
              </div>
            )
          })}
          {switches.map((f) => (
            <label key={f} className="flex items-center gap-2 self-center">
              <input type="checkbox" checked={values[f] === true} disabled={disabled}
                     onChange={(e) => setValues({ ...values, [f]: e.target.checked })}
                     className="accent-primary" />
              <span className="font-medium">{SETTING_LABEL[f] ?? f}</span>
            </label>
          ))}
        </div>
        {problems.length > 0 && !blocked && (
          <Notice className="mt-3">{problems.join(' ')}</Notice>
        )}
        {message && <Notice tone={message.tone} className="mt-3">{message.text}</Notice>}
        <div className="mt-4 flex items-center gap-4">
          <button type="submit" disabled={disabled || problems.length > 0}
                  className={cn('inline-flex h-9 items-center rounded-sm bg-primary px-4 text-[0.88rem] font-medium text-primary-foreground',
                                disabled || problems.length ? 'cursor-not-allowed opacity-50' : 'hover:opacity-90')}>
            {sending ? 'Starting…' : 'Fetch more'}
          </button>
          <span className="caption">A fetch-more counts as one of today’s collection runs.</span>
        </div>
      </form>
      {agent === 'pubmed' && (
        <GeneSearch meta={meta}
                    blocked={!!active || meta.status !== 'done' || latest !== meta.version}
                    onChanged={onChanged} />
      )}
    </>
  )
}

/** PubMed only: a targeted search adds papers for one gene to the version, no new version. */
function GeneSearch({ meta, blocked, onChanged }: {
  meta: VersionMeta
  blocked: boolean
  onChanged?: () => void
}) {
  const [gene, setGene] = useState('')
  const [sending, setSending] = useState(false)
  const [message, setMessage] = useState<Message | null>(null)
  const symbol = gene.trim()

  async function search(e: FormEvent) {
    e.preventDefault()
    if (!symbol || blocked || sending) return
    setSending(true)
    setMessage(null)
    try {
      const reply = await api.post<TargetedSearchReply>(
        `/runs/${encodeURIComponent(meta.disease_id)}/fetch-more`,
        { agent: 'pubmed', params: {}, gene: symbol })
      if ('added' in reply) {
        setMessage({ tone: 'info', text: reply.added === 0
          ? `PubMed has no new papers for ${symbol}.`
          : `Added ${reply.added} paper${reply.added === 1 ? '' : 's'} for ${symbol}.` })
        if (reply.added > 0) onChanged?.()
      } else {
        setMessage({ tone: 'info', text: reply.message })
      }
    } catch (err) {
      const calm = err instanceof ApiError && [400, 409, 429].includes(err.status)
      setMessage({ tone: calm ? 'info' : 'error', text: errorText(err) })
    } finally {
      setSending(false)
    }
  }

  return (
    <form onSubmit={(e) => void search(e)} className="mt-8" aria-labelledby="gene-search">
      <h3 id="gene-search" className="font-medium">Search papers for one gene</h3>
      <p className="mt-1 text-[0.85rem] text-ink-muted">
        Adds more evidence papers for a gene of v{meta.version} without a new version. It counts as
        one question of today’s limit.
      </p>
      <div className="mt-3 flex items-end gap-3 text-[0.88rem]">
        <div className="flex flex-col gap-1">
          <label htmlFor="fm-gene" className="font-medium">Gene symbol</label>
          <input id="fm-gene" value={gene} onChange={(e) => setGene(e.target.value)} disabled={blocked}
                 placeholder="e.g. APOE" maxLength={32} autoComplete="off"
                 className="h-9 w-40 rounded-sm border border-input bg-white px-2 outline-none focus:border-primary disabled:opacity-60" />
        </div>
        <button type="submit" disabled={blocked || sending || !symbol}
                className={cn('inline-flex h-9 items-center rounded-sm border border-primary px-4 text-[0.88rem] font-medium text-primary',
                              blocked || sending || !symbol ? 'cursor-not-allowed opacity-50' : 'hover:bg-accent')}>
          {sending ? 'Searching…' : 'Search papers'}
        </button>
      </div>
      {message && <Notice tone={message.tone} className="mt-3">{message.text}</Notice>}
    </form>
  )
}

function LinkButton({ onClick, children }: { onClick: () => void; children: ReactNode }) {
  return (
    <button type="button" onClick={onClick} className="text-primary underline-offset-2 hover:underline">
      {children}
    </button>
  )
}
