// Sample data for the mock server (handlers.ts): the same records answer the unit and integration
// tests, every Storybook story and the visual suite's screenshots, so a screen looks the same in
// each. Dates are fixed, so screenshots do not change from day to day.
import type { Facets, ModelDetail } from '../../models'
import type { files } from './files'

/** A model of the mock library, and which of the four real files stands behind it. */
export type Held = ModelDetail & { file: keyof typeof files }

const lowPoly = {
  pack: 'low-poly',
  pack_title: 'Free low-poly models',
  author: 'Kenney',
  source: 'https://kenney.nl/assets/nature-kit',
  real_size: false,
  physics: false,
  vehicle: '',
}
const shared = {
  variant: '',
  status: 'approved' as const,
  aliases: [] as string[],
  meaning: '',
  tags: [] as string[],
  preferred: false,
  answers: true,
  decisions: [] as ModelDetail['decisions'],
  sounds: [] as ModelDetail['sounds'],
  levels: [] as ModelDetail['levels'],
  health: [] as ModelDetail['health'],
  parts: [] as ModelDetail['parts'],
  product: null as ModelDetail['product'],
  sha256: '12a256a7ebbf4fe5541700540ee4ae251c427dabd98c72fe24c413f009af9d3b',
  licence: 'CC0-1.0',
  created: '2026-11-09T09:12:00Z',
}
const turnedDown = { status: 'rejected' as const, note: '', actor: 'operator', created: '2026-11-09T10:00:00Z' }
const replaced = {
  status: 'superseded' as const,
  note: 'Its pack has a newer version.',
  actor: 'import',
  created: '2026-11-09T10:00:00Z',
}
const tree = {
  ...shared,
  ...lowPoly,
  concept_id: 1,
  name: 'tree',
  category: 'plant',
  aliases: ['oak tree'],
  size_bytes: 10_656,
  triangles: 196,
  width: 0.99,
  height: 1.9,
  depth: 1.15,
}

/** What the server holds in the healthy state: four approved, and one each that waits, was rejected and was replaced. */
export const library: Held[] = [
  { ...tree, id: 1, file: 'tree' },
  { ...tree, id: 2, file: 'treeInAutumn', variant: 'autumn' },
  {
    ...shared,
    id: 3,
    file: 'cushion',
    concept_id: 2,
    name: 'cushion',
    category: 'household',
    aliases: ['pillow'],
    tags: ['bedroom'],
    pack: 'kaykit-furniture',
    pack_title: 'KayKit Furniture Bits',
    author: 'Kay Lousberg',
    source: 'https://github.com/KayKit-Game-Assets/KayKit-Furniture-Bits-1.0',
    real_size: true,
    physics: false,
    vehicle: '',
    size_bytes: 19_700,
    triangles: 86,
    levels: [
      { level: 'full', triangles: 86, size_bytes: 19_700 },
      { level: 'medium', triangles: 52, size_bytes: 12_100 },
      { level: 'low', triangles: 24, size_bytes: 6_400 },
    ],
    width: 0.65,
    height: 0.2,
    depth: 0.5,
  },
  {
    ...shared,
    ...lowPoly,
    id: 4,
    file: 'baguette',
    concept_id: 3,
    name: 'baguette',
    category: 'food',
    tags: ['bread'],
    size_bytes: 23_596,
    triangles: 122,
    width: 0.83,
    height: 0.25,
    depth: 0.25,
  },
  { ...tree, id: 5, file: 'treeInAutumn', answers: false },
  { ...tree, id: 6, file: 'treeInAutumn', answers: false, status: 'candidate' },
  { ...tree, id: 7, file: 'treeInAutumn', answers: false, status: 'rejected', decisions: [turnedDown] },
  { ...tree, id: 8, file: 'treeInAutumn', answers: false, status: 'superseded', decisions: [replaced] },
]

/** A library of 100 approved models, for paging: three pages of 48. */
export const longLibrary: Held[] = Array.from({ length: 100 }, (_, i) => ({ ...library[i % 4], id: i + 1 }))

/** The counts the server gives for a list, as library.facets does: approved models only. */
export function facetsOf(models: Held[]): Facets {
  const approved = models.filter(m => m.status === 'approved')
  const categories: Record<string, number> = {}
  for (const m of approved) categories[m.category] = (categories[m.category] ?? 0) + 1
  const packs = [...new Map(models.map(m => [m.pack, m])).values()].map(m => ({
    slug: m.pack,
    title: m.pack_title,
    author: m.author,
    licence: m.licence,
    home: m.source,
    models: approved.filter(a => a.pack === m.pack).length,
  }))
  return { models: approved.length, concepts: new Set(approved.map(m => m.name)).size, categories, packs }
}
