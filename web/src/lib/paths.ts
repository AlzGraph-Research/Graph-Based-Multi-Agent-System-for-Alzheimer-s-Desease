import { useSearchParams } from 'react-router'
import { useRun } from '@/state/run'

/** `/disease/<id>/<sub>`, plus `?v=<n>` for a version; `sub` '' is the disease root. */
export function diseasePath(diseaseId: string, sub = 'reports', version?: number | null): string {
  const base = `/disease/${encodeURIComponent(diseaseId)}`
  const path = sub ? `${base}/${sub}` : base
  return typeof version === 'number' ? `${path}?v=${version}` : path
}

/** Builds a `<Link to>` for a sub-page of the selected disease, keeping the current `?v=`. */
export function useDiseaseLink(): (sub: string) => { pathname: string; search: string } {
  const { diseaseId } = useRun()
  const [params] = useSearchParams()
  const v = params.get('v')
  return (sub) => {
    if (!diseaseId) return { pathname: '/', search: '' }
    const pathname = diseasePath(diseaseId, sub)
    return { pathname, search: v ? `?v=${encodeURIComponent(v)}` : '' }
  }
}
