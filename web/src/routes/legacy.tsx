import { useEffect } from 'react'
import { Navigate, useNavigate, useParams, useSearchParams } from 'react-router'
import { api } from '@/api/client'
import type { DiscoveryDoc } from '@/api/types'
import { diseasePath } from '@/lib/paths'

/** An old `?d=<disease>&v=<n>` link: the same page under `/disease/<d>/…`, or `/` without `?d=`.
 *  `sub` is the page below the disease; `/collect/:agent` becomes `data/:agent`. */
export function LegacyRedirect({ sub }: { sub: string }) {
  const [params] = useSearchParams()
  const { agent } = useParams()
  const d = params.get('d')
  if (!d) return <Navigate to="/" replace />
  const v = params.get('v')
  const n = v !== null && Number.isInteger(Number(v)) ? Number(v) : null
  return <Navigate replace to={diseasePath(d, agent ? `${sub}/${agent}` : sub, n)} />
}

/** An old `/reports/<id>` link: look the discovery up for its disease and version. */
export function LegacyReportRedirect() {
  const { discoveryId = '' } = useParams()
  const navigate = useNavigate()
  useEffect(() => {
    let live = true
    api.get<DiscoveryDoc>(`/discoveries/${encodeURIComponent(discoveryId)}`).then(
      (doc) => live && void navigate(
        diseasePath(doc.disease_id, `reports/${encodeURIComponent(discoveryId)}`, doc.version),
        { replace: true }),
      () => live && void navigate('/', { replace: true }),
    )
    return () => { live = false }
  }, [discoveryId, navigate])
  return null
}
