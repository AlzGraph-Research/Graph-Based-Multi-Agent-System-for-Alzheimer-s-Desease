import { useCallback } from 'react'
import { useSearchParams } from 'react-router'
import { diseasePath } from '@/lib/paths'
import { useRun } from '@/state/run'

/** Builds a `<Link to>` for a sub-page of the selected disease, keeping the current `?v=`. */
export function useDiseaseLink(): (sub: string) => { pathname: string; search: string } {
  const { diseaseId } = useRun()
  const [params] = useSearchParams()
  const v = params.get('v')
  return useCallback((sub: string) => {
    if (!diseaseId) return { pathname: '/', search: '' }
    const pathname = diseasePath(diseaseId, sub)
    return { pathname, search: v ? `?v=${encodeURIComponent(v)}` : '' }
  }, [diseaseId, v])
}
