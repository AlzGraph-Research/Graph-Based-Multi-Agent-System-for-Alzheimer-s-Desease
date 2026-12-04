import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '@/api/client'
import type { AgentResult, AskBody, AskReply, GeneTable, Limits } from '@/api/types'
import { errorText, useApi } from '@/api/useApi'
import { Notice } from '@/components/Notice'
import { PageHeader } from '@/components/PageHeader'
import { TraceTimeline } from '@/components/TraceTimeline'
import { Card } from '@/components/report/Blocks'
import { PmidText } from '@/components/report/PmidText'
import { IN_SILICO_LINE } from '@/lib/format'
import { cn } from '@/lib/utils'
import { useRun } from '@/state/run'
import { runProblem } from '@/state/runStatus'

const MAX_CHARS = 2000

type Outcome =
  | { kind: 'answer'; result: AgentResult }
  | { kind: 'notice'; text: string; tone: 'info' | 'error' }

interface Turn {
  id: number
  question: string
  outcome: Outcome | null // null while the agents are working
}

/** The chat's reply as something to show: an answer, or a calm notice for a refusal. */
function outcomeOf(reply: AskReply): Outcome {
  if (reply.status === 'ok' && reply.result) return { kind: 'answer', result: reply.result }
  return { kind: 'notice', tone: 'info',
           text: reply.message ?? 'The question could not be answered.' }
}

/** Examples tuned to the disease and, once the genes load, to its top novel candidate. */
function examples(disease: string, topGene: string | undefined): string[] {
  return [
    'Which candidate genes link to synaptic pathways?',
    topGene ? `What evidence supports ${topGene}?` : 'Which candidate gene has the most literature support?',
    `Which pathways connect the known ${disease} genes?`,
  ]
}

/** Ask the agents: a chat over one collected run. History lives in this page's state only. */
export function Ask() {
  const run = useRun()
  const problem = runProblem(run)
  const { meta, diseaseId, version } = run
  const [turns, setTurns] = useState<Turn[]>([])
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState(false)
  const [limits, setLimits] = useState<Limits | null>(null)
  const next = useRef(1)
  const end = useRef<HTMLDivElement>(null)

  const refreshLimits = useCallback(async () => {
    try {
      setLimits(await api.get<Limits>('/limits'))
    } catch {
      setLimits(null)
    }
  }, [])
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- state is set after the fetch resolves
    void refreshLimits()
  }, [refreshLimits])

  // A different run is another conversation.
  const runKey = `${diseaseId}|${version}`
  const [seenRun, setSeenRun] = useState(runKey)
  if (seenRun !== runKey && !pending) {
    setSeenRun(runKey)
    setTurns([])
  }

  const genesPath = !problem && diseaseId && version !== null
    ? `/runs/${encodeURIComponent(diseaseId)}/v/${version}/genes` : null
  const topGene = useApi<GeneTable>(genesPath).data?.rows[0]?.gene

  useEffect(() => { end.current?.scrollIntoView?.({ block: 'nearest' }) }, [turns])

  const sessionLeft = limits?.session_remaining
  const dayLeft = limits?.questions_remaining
  const exhausted = limits !== null && (limits.session_remaining <= 0 || limits.questions_remaining <= 0)
  const blocked = problem !== null || exhausted

  async function ask(question: string) {
    const q = question.trim()
    if (!q || pending || blocked || !diseaseId || version === null) return
    const id = next.current++
    setTurns((t) => [...t, { id, question: q, outcome: null }])
    setDraft('')
    setPending(true)
    let outcome: Outcome
    try {
      const body: AskBody = { disease_id: diseaseId, version, question: q }
      outcome = outcomeOf(await api.post<AskReply>('/ask', body))
    } catch (e) {
      outcome = { kind: 'notice', tone: 'error', text: errorText(e) }
    }
    setTurns((t) => t.map((x) => (x.id === id ? { ...x, outcome } : x)))
    setPending(false)
    void refreshLimits()
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    void ask(draft)
  }

  const limitText = limits === null ? null
    : exhausted
      ? (limits.session_remaining <= 0
        ? 'You have used all your questions for this session.'
        : 'Today\u2019s question limit for the public demo is reached. It resets at 00:00 UTC.')
      : `${sessionLeft} ${sessionLeft === 1 ? 'question' : 'questions'} left this session · ${dayLeft} left today`

  return (
    <article>
      <PageHeader eyebrow="4 · RESULTS" title="Ask the agents" />
      <p className="caption -mt-2 mb-5 italic">{IN_SILICO_LINE}</p>
      <div className="prose-serif max-w-[44rem]">
        <p>
          Ask about the genes, pathways and papers of this run. The agents plan, query the
          knowledge graph, and check every citation before answering.
        </p>
      </div>

      {problem && <Notice tone={problem.tone} className="mt-4">{problem.text}</Notice>}

      {!problem && turns.length === 0 && meta && (
        <div className="mt-4">
          <div className="mb-2 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">TRY ASKING</div>
          <div className="flex flex-wrap gap-2">
            {examples(meta.disease_name, topGene).map((q) => (
              <button key={q} type="button" disabled={blocked || pending} onClick={() => void ask(q)}
                      className="border border-rule bg-white px-3 py-1.5 text-left text-[0.84rem] hover:bg-panel disabled:opacity-50">
                {q}
              </button>
            ))}
          </div>
        </div>
      )}

      <ol className="mt-6 space-y-8" aria-label="Conversation">
        {turns.map((t) => <TurnView key={t.id} turn={t} />)}
      </ol>
      <div ref={end} />

      <form onSubmit={onSubmit} className="mt-8 border-t border-rule pt-4">
        <label htmlFor="ask-input" className="mb-1 block text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">
          YOUR QUESTION
        </label>
        <div className="flex gap-2">
          <textarea id="ask-input" rows={2} value={draft} maxLength={MAX_CHARS}
                    disabled={blocked || pending}
                    onChange={(e) => setDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void ask(draft) }
                    }}
                    placeholder={blocked ? 'Asking is paused for this run.' : 'e.g. What evidence supports the top candidate?'}
                    className="min-h-[3.2rem] flex-1 resize-y border border-rule bg-white px-3 py-2 text-[0.92rem] disabled:bg-panel disabled:text-ink-muted" />
          <button type="submit" disabled={blocked || pending || !draft.trim()}
                  className="self-end border border-primary bg-primary px-4 py-2 text-[0.88rem] text-white disabled:opacity-50">
            Ask
          </button>
        </div>
        {limitText && (
          <p className={cn('mt-2 text-[0.8rem]', exhausted ? 'text-ink' : 'text-ink-muted')}
             role={exhausted ? 'status' : undefined}>
            {limitText}
          </p>
        )}
      </form>
    </article>
  )
}

function TurnView({ turn }: { turn: Turn }) {
  const o = turn.outcome
  return (
    <li>
      <h2 className="font-sans text-[0.95rem] font-semibold">
        <span className="mr-2 text-[0.7rem] font-medium tracking-[0.08em] text-ink-muted">YOU</span>
        {turn.question}
      </h2>
      <div className="mt-3">
        {o === null && <Notice className="animate-pulse">The agents are working…</Notice>}
        {o?.kind === 'notice' && <Notice tone={o.tone}>{o.text}</Notice>}
        {o?.kind === 'answer' && <Answer result={o.result} id={turn.id} />}
      </div>
    </li>
  )
}

function Answer({ result, id }: { result: AgentResult; id: number }) {
  const [open, setOpen] = useState(false)
  return (
    <div>
      {result.answer.split(/\n{2,}/).map((p, i) => (
        <p key={i} className="prose-serif mb-[0.9em] whitespace-pre-line">
          <PmidText text={p} />
        </p>
      ))}
      {result.stopped_by_budget && (
        <Notice className="mb-3">The agents reached their budget for this question and stopped early.</Notice>
      )}
      {result.cards.map((c, i) => (
        <Card key={c.gene} b={{ type: 'card', card: c, ref_numbers: {} }} n={i + 1}
              linkPmids idPrefix={`ask-${id}`} />
      ))}
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
              className="mt-2 text-[0.82rem] text-primary underline-offset-2 hover:underline">
        {open ? 'Hide how the agents worked' : 'Show how the agents worked'}
      </button>
      {open && <div className="mt-2"><TraceTimeline trace={result.trace} /></div>}
    </div>
  )
}
