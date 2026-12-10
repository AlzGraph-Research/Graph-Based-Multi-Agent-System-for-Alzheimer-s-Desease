import type { AgentName, RunStatus } from '@/api/types'
import type { RunState } from './run'

export interface RunProblem {
  tone: 'info' | 'error'
  text: string
}

const AGENT_LABEL: Record<AgentName, string> = {
  opentargets: 'Open Targets',
  string: 'STRING',
  pathways: 'Pathways',
  pubmed: 'PubMed',
}

const STATUS_WORD: Record<RunStatus, string> = {
  queued: 'waiting',
  running: 'running',
  done: 'done',
  failed: 'failed',
}

/** Why the selected run has no results to show yet, or null when it is a finished version.
 *  Pages that read a version's data show this instead of empty content. */
export function runProblem(run: RunState, agent?: AgentName): RunProblem | null {
  const { meta, diseaseId, version, loading, error, runs } = run
  if (meta?.status === 'done') return null
  if (meta === null) {
    if (loading) return { tone: 'info', text: 'Loading the runs…' }
    if (error) return { tone: 'info', text: 'There is nothing to show until the runs can be loaded.' }
    if (diseaseId === null || runs.length === 0) {
      return { tone: 'info', text: 'No collection run exists yet. Search for a disease on the first page to start one.' }
    }
    if (!runs.some((r) => r.disease_id === diseaseId)) {
      return { tone: 'info', text: `There is no run for ${diseaseId}. Search for it on the first page.` }
    }
    if (version === null) {
      return { tone: 'info', text: `${diseaseId} has no finished version yet. Choose another version in the sidebar.` }
    }
    return { tone: 'info', text: `There is no version v${version} of ${diseaseId}. Choose another version in the sidebar.` }
  }
  const name = `${meta.disease_name} v${meta.version}`
  if (meta.status === 'failed') {
    return { tone: 'error',
             text: `${name} failed${meta.error ? `: ${meta.error}` : ''}. Choose another version in the sidebar.` }
  }
  const step = agent && meta.agents[agent]
    ? ` The ${AGENT_LABEL[agent]} agent is ${STATUS_WORD[meta.agents[agent]!]}.` : ''
  return { tone: 'info',
           text: `${name} is still collecting data.${step} Results appear here when every agent has finished.` }
}
