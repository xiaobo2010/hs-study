import { buildPlotSvg, samplePlotFunction, type PlotState, type PlotSvgOptions } from '../../src/lib/math-lab'

export function render(state: PlotState, options: PlotSvgOptions = {}) {
  return buildPlotSvg(state, options)
}

export function extent(expression: string, range: [number, number]) {
  const sample = samplePlotFunction(expression, range, 4000)
  let min = Infinity
  let max = -Infinity
  for (const point of sample.points) {
    if (!point) continue
    if (point.y < min) min = point.y
    if (point.y > max) max = point.y
  }
  return { error: sample.error, min, max }
}
