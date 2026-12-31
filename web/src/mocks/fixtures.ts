import type { Schema } from '../api.generated'
// Sample data for the mock server (handlers.ts): the same records answer the unit and integration
// tests, every Storybook story and the visual suite's screenshots, so a screen looks the same in
// each. Dates are fixed, so screenshots do not change from day to day.
import type { Facets, PictureDetail, PictureSummary, RequestOut, Settings, SystemStatus } from '../api'

export const defaultSettings: Settings = {
  default_look: 'noto',
  cache_gb: '5',
  texture_size: '2048',
  texture_mb: '8',
  agent_url: '',
  agent_runs_url: '',
  author_model: '',
  judge_model: '',
  quake2_palette: '',
}

const names: [string, string][] = [
  ['cat', 'animals-nature'],
  ['dog', 'animals-nature'],
  ['elephant', 'animals-nature'],
  ['apple', 'food-drink'],
  ['banana', 'food-drink'],
  ['pine tree', 'animals-nature'],
  ['house', 'travel-places'],
  ['bicycle', 'travel-places'],
]

/** A tiny two-colour picture, so a test or screenshot has something real to draw (the mock serves it as the PNG). */
export const squareSvg = (fill: string) =>
  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64"><circle cx="32" cy="32" r="26" fill="${fill}"/></svg>`

/** `n` pictures, oldest first, as `GET /api/pictures` returns them: every fifth waits for approval. */
export function makePictures(n: number): PictureSummary[] {
  return Array.from({ length: n }, (_, i) => {
    const [name, category] = names[i % names.length]
    const lucide = i % 7 === 6
    return {
      id: i + 1,
      name: i < names.length ? name : `${name} ${Math.floor(i / names.length) + 1}`,
      category,
      heading: '',
      subject_group: '',
      look: lucide ? 'lucide' : 'noto',
      status: i % 5 === 4 ? 'candidate' : 'approved',
      origin: 'imported',
      concept_id: (i % names.length) + 1 + names.length * Math.floor(i / names.length),
      picture_tags: [],
      preferred: false,
    }
  })
}

/** What the server holds in the healthy state: eight pictures, one waiting for approval. */
export const initialPictures = makePictures(8)

/** A big library, for paging: 130 pictures, so the Library needs three pages of 48. */
export const longLibrary = makePictures(130)

export function detailOf(p: PictureSummary): PictureDetail {
  const lucide = p.look === 'lucide'
  return {
    id: p.id,
    name: p.name,
    plural: `${p.name}s`,
    category: p.category,
    heading: p.heading,
    subject_group: p.subject_group,
    tags: ['pet', 'animal'].slice(0, p.id % 3),
    kind: 'illustration',
    spec: null,
    spec_version: null,
    regions: null,
    look: p.look,
    look_title: lucide ? 'Lucide line icons' : 'Noto colour emoji',
    licence: lucide ? 'ISC' : 'Apache-2.0',
    attribution: lucide ? 'Lucide contributors' : 'Google',
    origin: p.origin,
    concept_id: p.concept_id,
    picture_tags: p.picture_tags,
    preferred: p.preferred,
    svg_sha256: 'a'.repeat(64),
    source_ref: `${p.look}:${p.name.replace(' ', '-')}`,
    status: p.status,
    created: '2026-12-20T10:00:00Z',
    decided: null,
    drawing: null,
    others: [],
  }
}

/** A two-step tree over the mock library: at the top one category holding everything, inside it nothing narrower. */
export function browseOf(query: URLSearchParams, list: { id: number }[]): Schema<'BrowseView'> {
  const node = query.get('node') ?? ''
  const kind = query.get('kind')
  const branch = {
    ...(kind === 'materials' ? { key: 'wood', label: 'Wood' } : { key: 'living', label: 'Living things' }),
    count: list.length,
    previews: kind === 'sounds' ? [] : list.slice(0, 2).map(p => p.id),
  }
  return {
    node,
    trail: node ? [{ key: branch.key, label: branch.label }] : [],
    branches: node ? [] : [branch],
    total: list.length,
    loose: node ? list.length : 0,
  }
}

export function facetsOf(list: PictureSummary[]): Facets {
  const count = (pick: (p: PictureSummary) => string) => {
    const tally = new Map<string, number>()
    for (const p of list) tally.set(pick(p), (tally.get(pick(p)) ?? 0) + 1)
    return [...tally].sort(([a], [b]) => a.localeCompare(b)).map(([name, n]) => ({ name, count: n }))
  }
  return { total: list.length, looks: count(p => p.look), categories: count(p => p.category), statuses: count(p => p.status) }
}

/** Requests, newest first: one answered, one for a picture that is not approved, one open. */
export const initialRequests: RequestOut[] = [
  {
    id: 3,
    name: 'unicorn',
    audience: null,
    note: 'for a story',
    created: '2026-12-20T11:30:00Z',
    state: 'open',
    picture_id: null,
    spec: null,
  },
  {
    id: 2,
    name: 'banana',
    audience: 'lucide',
    note: '',
    created: '2026-12-20T11:00:00Z',
    state: 'unapproved',
    picture_id: null,
    spec: null,
  },
  { id: 1, name: 'cat', audience: null, note: '', created: '2026-12-20T10:30:00Z', state: 'answered', picture_id: 1, spec: null },
]

/** The first concept with a choice to make: cat has two more pictures, one approved in another look and one waiting. */
export const catPictures: PictureSummary[] = [
  { ...initialPictures[0], id: 101, look: 'child-vivid', origin: 'generated', picture_tags: ['side-view'] },
  { ...initialPictures[0], id: 102, look: 'child-vivid', origin: 'generated', status: 'candidate' },
]

export const GB = 1e9

const home = (total: number, free: number) => [
  { name: 'home', path: '/home/ada/.etch', exists: true, total_bytes: total, free_bytes: free },
]

export const systemStatus: SystemStatus = {
  version: '0.1.0',
  commit: '1427b94c0ffee5ea1d2b3c4d5e6f708192a3b4c5',
  python: '3.13.1',
  platform: 'Linux-6.8.0-x86_64-with-glibc2.39',
  started_at: '2026-12-20T08:00:00Z',
  folders: home(512 * GB, 210.4 * GB),
  services: [],
  pictures: initialPictures.length,
  approved: initialPictures.filter(p => p.status === 'approved').length,
  requests: initialRequests.length,
  models: 0,
  home_bytes: 18_432,
}

/** The same server with its disk past the "nearly full" threshold. */
export const systemNearlyFull: SystemStatus = { ...systemStatus, home_bytes: 2.4 * GB, folders: home(512 * GB, 20 * GB) }

/** A cart with two wheels and a flag fixed to it, as a model would propose it for picture 1. */
export const initialTags = (): Schema<'TagsOut'>[] => [
  {
    id: 1,
    picture_id: 1,
    status: 'candidate',
    source: 'claude-sonnet',
    note: '',
    created: '2026-12-26T12:00:00Z',
    tags: {
      parts: [
        { name: 'cart', moves: 'body', elements: [0], parent: null, pivot: null, limits: null, travel: null, turn: 'either' },
        { name: 'front wheel', moves: 'wheel', elements: [1], parent: 'cart', pivot: [20, 48], limits: null, travel: null, turn: 'either' },
        { name: 'flag', moves: 'attached', elements: [2], parent: 'cart', pivot: null, limits: null, travel: null, turn: 'either' },
      ],
    },
  },
]
