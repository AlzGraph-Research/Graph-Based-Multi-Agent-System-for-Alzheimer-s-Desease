/** `/disease/<id>/<sub>`, plus `?v=<n>` for a version; `sub` '' is the disease root. */
export function diseasePath(diseaseId: string, sub = 'reports', version?: number | null): string {
  const base = `/disease/${encodeURIComponent(diseaseId)}`
  const path = sub ? `${base}/${sub}` : base
  return typeof version === 'number' ? `${path}?v=${version}` : path
}
