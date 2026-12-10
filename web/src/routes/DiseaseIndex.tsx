import { Navigate, useLocation } from 'react-router'

/** `/disease/<id>` opens the reports and keeps `?v=`. */
export function DiseaseIndex() {
  const { search } = useLocation()
  return <Navigate to={{ pathname: 'reports', search }} replace />
}
