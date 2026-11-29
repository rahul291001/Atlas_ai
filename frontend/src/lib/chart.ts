// Chart tokens. Categorical order validated for the dark surface (#0b1024) with
// the dataviz palette validator: lightness band, chroma, CVD and contrast all PASS.
export const SERIES = ['#0891b2', '#8b5cf6', '#ec4899', '#d97706'] as const
export const GRID = 'rgba(148,163,255,0.08)'
export const AXIS = '#5a6390'
export const TEXT = '#8d97c2'

export const tooltipStyle = {
  contentStyle: {
    background: 'rgba(7,10,24,0.95)',
    border: '1px solid rgba(148,163,255,0.22)',
    borderRadius: 12,
    boxShadow: '0 10px 30px -10px rgba(0,0,0,0.8)',
    color: '#e6ebff',
    fontSize: 12,
  },
  labelStyle: { color: '#8d97c2', marginBottom: 4 },
  itemStyle: { color: '#e6ebff', padding: 0 },
  cursor: { fill: 'rgba(34,211,238,0.06)' },
}
