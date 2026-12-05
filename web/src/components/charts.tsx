import {
  Bar, BarChart, CartesianGrid, Cell, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import type { BarChart as BarData, HistogramChart } from '@/api/types'
import { CHART } from '@/lib/colours'
import { fmt } from '@/lib/format'

const LOG_TICKS = [0, 10, 100, 1_000, 10_000, 100_000, 1_000_000]
const TICK = { fontSize: 11, fill: CHART.axis, fontFamily: CHART.font }
const AXIS_LABEL = { fontSize: 11, fill: CHART.axis, fontFamily: CHART.font }
const TOOLTIP = {
  contentStyle: { fontFamily: CHART.font, fontSize: 12, borderColor: CHART.grid, borderRadius: 3 },
  cursor: { fill: '#f7f6f2' },
}

/** Score histogram; bins at or above `highlightFrom` are drawn in the accent colour.
 *  The y axis is symmetric-log so the long tail of weak associations stays readable. */
export function HistogramPlot({ chart, highlightFrom, xLabel, yLabel }: {
  chart: HistogramChart
  highlightFrom?: number
  xLabel: string
  yLabel: string
}) {
  const data = chart.series.map((b) => ({
    bin: `${b.bin_start.toFixed(2)}–${b.bin_end.toFixed(2)}`,
    start: b.bin_start.toFixed(2),
    count: b.count,
    on: highlightFrom !== undefined && b.bin_start >= highlightFrom - 1e-9,
  }))
  const max = Math.max(1, ...data.map((d) => d.count))
  const top = 10 ** Math.ceil(Math.log10(max))
  return (
    <ResponsiveContainer width="100%" height={260} initialDimension={{ width: 800, height: 260 }}>
      <BarChart data={data} margin={{ top: 8, right: 8, bottom: 24, left: 8 }} barCategoryGap={1}>
        <CartesianGrid vertical={false} stroke={CHART.grid} />
        <XAxis dataKey="start" tick={TICK} tickLine={false} axisLine={{ stroke: CHART.axis }}
               interval={1} label={{ value: xLabel, position: 'insideBottom', offset: -16, ...AXIS_LABEL }} />
        <YAxis scale="symlog" domain={[0, top]} ticks={LOG_TICKS.filter((t) => t <= top)}
               tick={TICK} tickLine={false} axisLine={false}
               tickFormatter={(v: number) => fmt(v)} width={56}
               label={{ value: yLabel, angle: -90, position: 'insideLeft', offset: 4, ...AXIS_LABEL,
                        style: { textAnchor: 'middle' } }} />
        <Tooltip {...TOOLTIP} labelFormatter={(_, p) => `Score ${p?.[0]?.payload?.bin ?? ''}`}
                 formatter={(v) => [fmt(v as number), 'Genes']} />
        <Bar dataKey="count" isAnimationActive={false}>
          {data.map((d) => <Cell key={d.bin} fill={d.on ? CHART.accent : CHART.muted} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

/** Vertical bars, one per label (e.g. genes), all in the accent colour. */
export function BarPlot({ chart, yLabel, valueName }: {
  chart: BarData
  yLabel: string
  valueName: string
}) {
  return (
    <ResponsiveContainer width="100%" height={280} initialDimension={{ width: 800, height: 280 }}>
      <BarChart data={chart.series} margin={{ top: 8, right: 8, bottom: 8, left: 8 }}>
        <CartesianGrid vertical={false} stroke={CHART.grid} />
        <XAxis dataKey="label" tick={{ ...TICK, fontSize: 10 }} tickLine={false} interval={0}
               angle={-50} textAnchor="end" height={56} axisLine={{ stroke: CHART.axis }} />
        <YAxis tick={TICK} tickLine={false} axisLine={false} width={64}
               tickFormatter={(v: number) => fmt(v)}
               label={{ value: yLabel, angle: -90, position: 'insideLeft', offset: 0, ...AXIS_LABEL,
                        style: { textAnchor: 'middle' } }} />
        <Tooltip {...TOOLTIP} formatter={(v) => [fmt(v as number), valueName]} />
        <Bar dataKey="value" fill={CHART.accent} isAnimationActive={false} />
      </BarChart>
    </ResponsiveContainer>
  )
}

/** Horizontal bars for long category names (e.g. pathways), accent colour. */
export function HBarPlot({ data, valueName }: {
  data: { label: string; value: number }[]
  valueName: string
}) {
  const short = data.map((d) => ({ ...d, short: d.label.length > 44 ? d.label.slice(0, 42) + '…' : d.label }))
  return (
    <ResponsiveContainer width="100%" height={28 + data.length * 22}
                         initialDimension={{ width: 800, height: 28 + data.length * 22 }}>
      <BarChart data={short} layout="vertical" margin={{ top: 4, right: 16, bottom: 4, left: 8 }}>
        <CartesianGrid horizontal={false} stroke={CHART.grid} />
        <XAxis type="number" tick={TICK} tickLine={false} axisLine={{ stroke: CHART.axis }} />
        <YAxis type="category" dataKey="short" tick={TICK} tickLine={false} axisLine={false} width={290}
               interval={0} />
        <Tooltip {...TOOLTIP} labelFormatter={(_, p) => p?.[0]?.payload?.label ?? ''}
                 formatter={(v) => [fmt(v as number), valueName]} />
        <Bar dataKey="value" fill={CHART.accent} isAnimationActive={false} barSize={12} />
      </BarChart>
    </ResponsiveContainer>
  )
}
