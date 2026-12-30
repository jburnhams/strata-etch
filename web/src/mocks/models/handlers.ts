// The models' half of the mock server (../handlers.ts): MSW handlers for every endpoint the model screens call, answering like a healthy server.
// One set serves the jsdom tests (Node, tests/utils/server.ts), Storybook (a service worker,
// .storybook/preview.tsx) and the visual suite (Node, strata-visual.config.ts), so the app's real
// fetch, query and DataView code runs in all three and nothing is a module mock.
//
// The named handlers below each replace one route to put a test, story or screenshot into another
// state: `server.use(listError)` in a test, `msw.use(listError)` in a story's beforeEach,
// `states: { error: [listError] }` in the visual config.
import { delay, HttpResponse, http } from 'msw'
import type { Action, Candidate, Choices, Contested, ModelDetail, ModelPage } from '../../models'
import { files } from './files'
import { facetsOf, type Held, library, longLibrary } from './fixtures'

/** What the mock server holds. Writes change it, so a test can reject a model and see it gone. */
export const modelMock = { models: [...library] }

/** Back to the healthy state: call between tests and stories. */
export function resetModelMock() {
  modelMock.models = [...library]
}

// Matched as paths, so they answer whatever origin and base the app runs under.
const at = (path: string) => `*${path}`

const look = (id: number, name: string, textured: boolean) => ({
  id,
  concept_id: 900 + id,
  name,
  variant: '',
  family: name,
  colour: '#8b5a2b',
  metallic: 0,
  roughness: 0.6,
  status: 'approved',
  textured,
})
/** A model with a seat and legs: a surface, a plain material, and the seat's own colours. */
export const choices: Choices = {
  parts: [
    { id: 'seat', colours: [{ name: 'red', value: '#d32f2f' }] },
    { id: 'legs', colours: [] },
  ],
  materials: [look(1, 'leather', true), look(2, 'steel', false)],
  bakes: true,
}

/** The endpoints, as the server's paths (src/etch/solid/api.py; the same keys as api.generated.ts). */
export const paths = {
  models: '/api/models',
  facets: '/api/models/facets',
  model: '/api/models/:id',
  glb: '/api/models/:id/model.glb',
  still: '/api/models/:id/still.png',
  decision: '/api/models/:id/decision',
  candidates: '/api/models/:id/candidates',
  choices: '/api/models/:id/choices',
  compare: '/api/compare',
} as const

const refused = (detail: string, status = 400) => HttpResponse.json({ detail }, { status })
const down = () => new HttpResponse(null, { status: 503, statusText: 'Service Unavailable' })
const answer = ({ file: _file, ...m }: Held): ModelDetail => m

/** Serves `GET /api/models` from a list, as library.page does: every word somewhere, then a page after the last id held. */
export function modelPage(url: string, models: Held[]): ModelPage {
  const p = new URL(url).searchParams
  const words = (p.get('q') ?? '').toLowerCase().split(/\s+/).filter(Boolean)
  const said = (m: Held) => [m.name, m.variant, m.category, ...m.aliases, ...m.tags].join(' ')
  const found = models.filter(
    m =>
      m.status === (p.get('status') || 'approved') &&
      (!p.get('category') || m.category === p.get('category')) &&
      (!p.get('pack') || m.pack === p.get('pack')) &&
      words.every(w => said(m).includes(w)) &&
      m.id > Number(p.get('after') ?? 0),
  )
  const items = found.slice(0, Number(p.get('limit') ?? 60))
  return {
    items: items.map(({ id, name, variant, category, status, pack }) => ({ id, name, variant, category, status, pack })),
    next: found.length > items.length ? String(items[items.length - 1].id) : null,
    total: null,
  }
}

const open = (models: Held[]) => models.filter(m => m.status !== 'superseded')
const candidatesOf = (of: Held, models: Held[]): Candidate[] => {
  const same = open(models).filter(m => m.name === of.name)
  return (of.status === 'superseded' ? [of, ...same] : same).map(m => ({
    id: m.id,
    name: m.name,
    variant: m.variant,
    category: m.category,
    status: m.status,
    pack: m.pack,
    preferred: m.preferred,
    answers: m.answers,
    triangles: m.triangles,
    size_bytes: m.size_bytes,
    width: m.width,
    height: m.height,
    depth: m.depth,
    real_size: m.real_size,
    author: m.author,
    pack_title: m.pack_title,
  }))
}
const contested = (models: Held[]): Contested[] => {
  const things = Map.groupBy(
    open(models).filter(m => m.status !== 'rejected'),
    m => m.name,
  )
  return [...things]
    .filter(([, found]) => found.length > 1)
    .map(([name, found]) => ({
      name,
      category: found[0].category,
      models: found.length,
      waiting: found.filter(m => m.status === 'candidate').length,
      ids: found.map(m => m.id),
    }))
}

const find = (id: unknown) => modelMock.models.find(m => m.id === Number(id))
const missing = (id: unknown) => refused(`There is no model ${String(id)}.`, 404)
const bytes = (base64: string) => Uint8Array.from(atob(base64), c => c.charCodeAt(0))
const binary = (base64: string, type: string) => HttpResponse.arrayBuffer(bytes(base64).buffer, { headers: { 'Content-Type': type } })

export const modelHandlers = [
  http.get(at(paths.facets), () => HttpResponse.json(facetsOf(modelMock.models))), // before :id, which it would match
  http.get(at(paths.models), ({ request }) => HttpResponse.json(modelPage(request.url, modelMock.models))),
  http.get(at(paths.compare), () => HttpResponse.json(contested(modelMock.models))),
  http.get(at(paths.candidates), ({ params }) => {
    const m = find(params.id)
    return m ? HttpResponse.json(candidatesOf(m, modelMock.models)) : missing(params.id)
  }),
  http.get(at(paths.choices), ({ params }) => (find(params.id) ? HttpResponse.json(choices) : missing(params.id))),
  http.get(at(paths.model), ({ params }) => {
    const m = find(params.id)
    return m ? HttpResponse.json(answer(m)) : missing(params.id)
  }),
  http.get(at(paths.glb), ({ params }) => {
    const m = find(params.id)
    return m ? binary(files[m.file].glb, 'model/gltf-binary') : missing(params.id)
  }),
  http.get(at(paths.still), ({ params }) => {
    const m = find(params.id)
    return m ? binary(files[m.file].still, 'image/png') : missing(params.id)
  }),
  http.post(at(paths.decision), async ({ params, request }) => {
    const m = find(params.id)
    if (!m) return missing(params.id)
    const { action } = (await request.json()) as { action: Action }
    if (action === 'prefer') {
      if (m.status !== 'approved') return refused(`Only an approved model can be preferred; this one is ${m.status}.`)
      modelMock.models = modelMock.models.map(o => (o.name === m.name ? { ...o, preferred: o === m, answers: o === m } : o))
    } else {
      const status = ({ approve: 'approved', reject: 'rejected', reopen: 'candidate' } as const)[action]
      const decisions = [...m.decisions, { status, note: '', actor: 'operator', created: '2026-11-09T10:30:00Z' }]
      modelMock.models = modelMock.models.map(o => (o === m ? { ...o, status, preferred: false, answers: false, decisions } : o))
    }
    return HttpResponse.json(answer(find(m.id) as Held))
  }),
]

// States. A request that never answers is "loading"; 503 is a server that is down. The app's query
// client retries once, so an error shows after about a second (tests turn retries off).

export const modelsLoading = http.get(at(paths.models), () => delay('infinite'))
export const modelsError = http.get(at(paths.models), down)
/** A library nothing was imported into: both reads the page makes. */
export const modelsEmpty = [
  http.get(at(paths.facets), () => HttpResponse.json(facetsOf([]))),
  http.get(at(paths.models), () => HttpResponse.json(modelPage('http://x/', []))),
]
/** 100 models, three pages of 48. */
export const modelsLong = [
  http.get(at(paths.facets), () => HttpResponse.json(facetsOf(longLibrary))),
  http.get(at(paths.models), ({ request }) => HttpResponse.json(modelPage(request.url, longLibrary))),
]

export const modelLoading = http.get(at(paths.model), () => delay('infinite'))
export const modelError = http.get(at(paths.model), down)
export const glbGone = http.get(at(paths.glb), () => refused('The file of this model is missing. Import its pack again.', 404))
export const decisionFails = http.post(at(paths.decision), down)

/** A server installed from a wheel (no source commit) whose home folder's disk could not be read. */

/** The cushion as a model of a real product, with what its shop says of it. */
export const productOf = (told: Partial<NonNullable<ModelDetail['product']>> = {}) =>
  http.get(at(paths.model), () => {
    const product: ModelDetail['product'] = {
      id: 'B000000001',
      kind: 'PILLOW',
      title: 'Velvet cushion with a hidden zip, 45 cm, blue',
      brand: 'A Brand',
      model_name: '',
      model_number: 'V-45',
      model_year: null,
      width_m: 0.45,
      height_m: 0.45,
      length_m: 0.15,
      weight_kg: 0.64,
      colours: ['Blue'],
      colour_codes: ['#1f3f5b'],
      materials: ['Velvet', 'Feathers'],
      fabrics: [],
      finishes: [],
      styles: ['Modern'],
      patterns: [],
      shapes: ['Square'],
      keywords: ['cushion', 'throw pillow'],
      points: ['The cover comes off to be washed.', 'Filled with feathers.'],
      description: '',
      categories: [],
      shop: 'example.org',
      country: 'GB',
      images: [],
      spin: '',
      ...told,
    }
    return HttpResponse.json({ ...library[2], real_size: true, product })
  })
export const ofAProduct = productOf()
