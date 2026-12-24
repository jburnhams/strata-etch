/*
 * Draws one strata-react picture as a standalone SVG: `node render.mjs` reads `{kind, params, look}` on stdin and writes
 * `{svg, alt}` on stdout (`{"list": true}` writes the kinds). The drawing code stays in strata-react, so a picture of a clock
 * is the clock a learner sees; this file only checks the parameters and turns theme classes into colours, since an SVG
 * file has no stylesheet. Built into the Python package by `npm run build` (see etch/coded.py).
 */
import { createElement, type ComponentType } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import {
  ArrayGrid,
  BaseTenBlocks,
  CLOCK_FACE_STYLES,
  COINS,
  DIGITAL_CLOCK_STYLES,
  NOTES,
  ClockFace,
  DigitalClock,
  EqualGroups,
  FLAG_CODES,
  FLAT_SHAPES,
  FillLevel,
  Flag,
  FlatShape,
  FractionShape,
  LengthBar,
  MeasuringJug,
  Money,
  NumberBond,
  NumberLine,
  Rekenrek,
  RULER_DIVISIONS,
  Ruler,
  SOLID_SHAPES,
  ScaleDial,
  Solid,
  TallyMarks,
  TenFrame,
  Thermometer,
} from 'strata-react'

type Params = Record<string, unknown>
type Kind = {
  component: ComponentType<never>
  /** Parameter names a request may give; anything else is refused, so a misspelling is never silently ignored. */
  required: string[]
  optional?: string[]
  /** Turns request parameters into the component's props. */
  props?: (p: Params) => Params
}

// strata-react's types rule these out at compile time; a request is only checked here.
const oneOf = (name: string, allowed: readonly unknown[]) => (p: Params) => {
  if (p[name] !== undefined && !allowed.includes(p[name])) throw new RangeError(`${name} must be one of ${allowed.join(', ')}`)
  return p
}

const scale = { required: ['value'], optional: ['min', 'max', 'step', 'labelEvery'] }
const scaleProps = (max: number, step: number, labelEvery: number) => (p: Params) => ({ min: 0, max, step, labelEvery, ...p })
const time = (p: Params) => {
  const { hours, minutes } = p as { hours: number; minutes: number }
  if (!Number.isInteger(hours) || hours < 0 || hours > 23 || !Number.isInteger(minutes) || minutes < 0 || minutes > 59)
    throw new RangeError('hours must be 0 to 23 and minutes 0 to 59')
  return p
}

export const KINDS: Record<string, Kind> = {
  clock: {
    component: ClockFace,
    required: ['hours', 'minutes'],
    optional: ['face'],
    props: p => oneOf('face', CLOCK_FACE_STYLES)(time(p)),
  },
  digital_clock: {
    component: DigitalClock,
    required: ['hours', 'minutes'],
    optional: ['face', 'hour12'],
    props: p => oneOf('face', DIGITAL_CLOCK_STYLES)(time(p)),
  },
  number_line: {
    component: NumberLine,
    required: ['min', 'max'],
    optional: ['marks', 'labelEvery'],
    props: p => ({ ...p, marks: (p.marks as number[] | undefined)?.map(value => ({ value })) }),
  },
  ten_frame: { component: TenFrame, required: ['count'], props: p => ({ frames: (p.count as number) > 10 ? 2 : 1, ...p }) },
  rekenrek: { component: Rekenrek, required: ['count'] },
  base_ten: { component: BaseTenBlocks, required: ['tens', 'ones'] },
  array: { component: ArrayGrid, required: ['rows', 'columns'] },
  equal_groups: { component: EqualGroups, required: ['groups', 'perGroup'] },
  number_bond: { component: NumberBond, required: ['whole', 'parts'] },
  fraction: {
    component: FractionShape,
    required: ['shape', 'parts', 'shaded'],
    props: oneOf('shape', ['circle', 'square', 'rectangle', 'triangle']),
  },
  money: { component: Money, required: ['pence'], props: oneOf('pence', [...COINS, ...NOTES]) },
  tally: { component: TallyMarks, required: ['count'] },
  thermometer: { component: Thermometer, ...scale, props: scaleProps(50, 1, 10) },
  measuring_jug: { component: MeasuringJug, ...scale, props: scaleProps(1000, 50, 2) },
  scale: { component: ScaleDial, ...scale, props: scaleProps(1000, 50, 2) },
  length_bar: { component: LengthBar, required: ['length'], optional: ['max', 'look', 'upright'] },
  fill_level: { component: FillLevel, required: ['level'] },
  ruler: {
    component: Ruler,
    required: ['length'],
    optional: ['unit', 'divisions'],
    props: p => {
      const unit = (oneOf('unit', Object.keys(RULER_DIVISIONS))(p).unit ?? 'cm') as keyof typeof RULER_DIVISIONS
      const max = unit === 'cm' ? 30 : 12
      if (!Number.isInteger(p.length) || (p.length as number) < 1 || (p.length as number) > max)
        throw new RangeError(`length must be 1 to ${max} ${unit}`)
      return oneOf('divisions', RULER_DIVISIONS[unit])(p)
    },
  },
  flat_shape: {
    component: FlatShape,
    required: ['shape'],
    optional: ['sides', 'ratio', 'fill', 'rotate'],
    props: p => {
      // A fill goes straight into the file, so only a plain hex colour: no url() or markup.
      if (p.fill !== undefined && !(typeof p.fill === 'string' && /^#[0-9a-fA-F]{6}$/.test(p.fill)))
        throw new RangeError('fill must be a colour like #e8590c')
      return oneOf('shape', FLAT_SHAPES)(p)
    },
  },
  solid: { component: Solid, required: ['shape'], optional: ['size', 'sides'], props: oneOf('shape', SOLID_SHAPES) },
  flag: { component: Flag, required: ['code'], props: oneOf('code', FLAG_CODES) },
}

/** The theme roles the drawings use, as colours, per look. */
type Theme = Record<string, string>
const EDUCATIONAL: Theme = {
  foreground: '#1d2733',
  card: '#ffffff',
  primary: '#2a5f8a',
  // The steps of the primary's ramp that shade a solid's three faces, light to dark.
  'primary-3': '#c4d9ea',
  'primary-5': '#8ab2d1',
  'primary-7': '#4f86b0',
  muted: '#eceff1',
  'muted-foreground': '#5b6670',
  accent: '#b86e00',
  danger: '#b3352c',
  success: '#2e7d4f',
  border: '#c5ccd3',
  'info-subtle': '#d8e9f5',
  info: '#1c6fb0',
  background: '#f4f6f8',
  'primary-foreground': '#ffffff',
  'coin-copper': '#c98a5e',
  'coin-silver': '#c9ced3',
  'coin-gold': '#e3bd55',
  'coin-ink': '#3a2e1c',
}
const VIVID: Theme = {
  ...EDUCATIONAL,
  primary: '#e8590c',
  'primary-3': '#ffd8a8',
  'primary-5': '#ffa94d',
  'primary-7': '#f76707',
  accent: '#7048e8',
  danger: '#e03131',
  success: '#2f9e44',
  muted: '#fff3bf',
  'info-subtle': '#a5d8ff',
  info: '#1c7ed6',
  background: '#fff9db',
  border: '#ffd43b',
}
export const THEMES: Record<string, Theme> = { 'child-vivid': VIVID, educational: EDUCATIONAL }

const WEIGHTS: Record<string, number> = { normal: 400, medium: 500, semibold: 600, bold: 700 }
// Classes that place the picture on a web page and draw nothing.
const LAYOUT = /^(block|inline-block|aspect-|w-|h-|max-w-|size-|tabular-nums|font-sans|select-none|overflow-|shrink-|mx-)/

function paint(className: string, theme: Theme): string {
  let out = ''
  for (const name of className.split(/\s+/).filter(Boolean)) {
    const colour = /^(fill|stroke)-([a-z]+(?:-[a-z]+)*(?:-\d+)?)(?:\/(\d+))?$/.exec(name)
    const weight = /^font-(\w+)$/.exec(name)?.[1]
    const opacity = /^opacity-(\d+)$/.exec(name)?.[1]
    if (colour && (colour[2] === 'none' || colour[2]! in theme)) {
      out += ` ${colour[1]}="${colour[2] === 'none' ? 'none' : theme[colour[2]!]}"`
      if (colour[3]) out += ` ${colour[1]}-opacity="${Number(colour[3]) / 100}"`
    } else if (weight && weight in WEIGHTS) out += ` font-weight="${WEIGHTS[weight]}"`
    else if (opacity) out += ` opacity="${Number(opacity) / 100}"`
    else if (!LAYOUT.test(name))
      // A class a strata-react update added: fail here rather than draw the shape black or leave it out.
      throw new Error(`the renderer has no colour or rule for the class ${name}`)
  }
  return out
}

function unescape(text: string): string {
  return text
    .replace(/&#x27;/g, "'")
    .replace(/&quot;/g, '"')
    .replace(/&amp;/g, '&')
}

export function draw(kind: string, params: Params, look: string): { svg: string; alt: string } {
  const spec = KINDS[kind]
  if (!spec) throw new RangeError(`there is no drawing called ${kind}; the drawings are ${Object.keys(KINDS).join(', ')}`)
  const theme = THEMES[look]
  if (!theme) throw new RangeError(`drawings come in the looks ${Object.keys(THEMES).join(' and ')}, not ${look}`)
  const allowed = [...spec.required, ...(spec.optional ?? [])]
  const unknown = Object.keys(params).filter(name => !allowed.includes(name))
  const missing = spec.required.filter(name => params[name] === undefined)
  if (unknown.length || missing.length) throw new RangeError(`${kind} takes ${allowed.join(', ')} (needs ${spec.required.join(', ')})`)
  const markup = renderToStaticMarkup(createElement(spec.component, (spec.props?.(params) ?? params) as never))
  const svgs = markup.match(/<svg[\s\S]*?<\/svg>/g)
  if (svgs?.length !== 1) throw new Error(`${kind} did not draw exactly one picture`)
  const source = svgs[0]
  const [, , width, height] = /viewBox="([^"]+)"/.exec(source)![1]!.split(/\s+/).map(Number)
  const alt = unescape(/aria-label="([^"]*)"/.exec(source)?.[1] ?? '')
  const body = source
    .replace(/^<svg[^>]*>/, '')
    .replace(/ (?:data-[\w-]+|aria-[\w-]+|role|tabindex|focusable)="[^"]*"/g, '')
    .replace(/ class="([^"]*)"/g, (_, classes: string) => paint(classes, theme))
  const rootClass = /^<svg[^>]*? class="([^"]*)"/.exec(source)?.[1] ?? ''
  const viewBox = /viewBox="([^"]+)"/.exec(source)![1]!
  return {
    svg:
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="${viewBox}" width="${width}" height="${height}" ` +
      `font-family="Instrument Sans" fill="${theme.foreground}"${paint(rootClass, theme).replace(/ fill="[^"]*"/, '')}>${body}`,
    alt,
  }
}

async function main(): Promise<void> {
  let input = ''
  for await (const chunk of process.stdin) input += chunk
  const ask = JSON.parse(input) as { list?: boolean; kind: string; params: Params; look: string }
  const answer = ask.list
    ? Object.fromEntries(Object.entries(KINDS).map(([name, k]) => [name, { required: k.required, optional: k.optional ?? [] }]))
    : draw(ask.kind, ask.params, ask.look)
  process.stdout.write(JSON.stringify(answer))
}

main().catch((error: unknown) => {
  process.stderr.write(error instanceof Error ? error.message : String(error))
  // 2: the request is wrong; 1: the renderer is.
  process.exitCode = error instanceof RangeError ? 2 : 1
})
