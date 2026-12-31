// The mock server: MSW handlers for every endpoint the app calls, answering like a healthy server.
// One set serves the jsdom tests (Node, tests/utils/server.ts), Storybook (a service worker,
// .storybook/preview.tsx) and the visual suite (Node, strata-visual.config.ts), so the app's real
// fetch, query and DataView code runs in all three and nothing is a module mock.
//
// The named handlers below each replace one route to put a test, story or screenshot into another
// state: `server.use(picturesError)` in a test, `msw.use(picturesError)` in a story's beforeEach,
// `states: { error: [picturesError] }` in the visual config.
import { delay, HttpResponse, http } from 'msw'
import type {
  CheckOut,
  ConceptDetail,
  ConceptSummary,
  DecisionOut,
  PictureDetail,
  PicturePage,
  PictureSummary,
  RequestOut,
  RequestPage,
  Settings,
} from '../api'
import type { Schema } from '../api.generated'
import {
  defaultSettings,
  detailOf,
  browseOf,
  facetsOf,
  initialPictures,
  initialRequests,
  initialTags,
  longLibrary,
  squareSvg,
  systemNearlyFull as nearlyFull,
  systemStatus,
} from './fixtures'
import { materialHandlers, materialMock, resetMaterialMock } from './materials/handlers'
import { modelHandlers, modelMock, resetModelMock } from './models/handlers'
import { resetSoundMock, soundHandlers, soundMock } from './sounds/handlers'
import { lookHandlers, resetLookMock } from './looks'

/** What the mock server holds. Writes change it, so a test can approve a picture and see it listed. */
type TagsOut = Schema<'TagsOut'>

export const mock = {
  settings: { ...defaultSettings } as Settings,
  pictures: [...initialPictures] as PictureSummary[],
  requests: [...initialRequests] as RequestOut[],
  /** Names merged into a concept, by its id. */
  also: {} as Record<number, string[]>,
  /** Tag sets for moving parts, newest first. */
  tags: initialTags(),
  variants: {} as Record<number, [facet: string, values: string[]]>,
  specs: {} as Record<number, ReturnType<typeof detailOf>['spec']>,
  regions: {} as Record<number, ReturnType<typeof detailOf>['regions']>,
  decisions: {} as Record<number, DecisionOut[]>,
  drawings: {} as Record<number, PictureDetail['drawing']>,
  others: {} as Record<number, PictureDetail['others']>,
  /** A kept library check by picture; `null` is a picture with none (the answer is null). */
  checks: {} as Record<number, CheckOut | null>,
}

/** Back to the healthy state: call between tests and stories. */
export function resetMock() {
  mock.settings = { ...defaultSettings }
  mock.pictures = initialPictures.map(picture => ({ ...picture }))
  mock.also = {}
  mock.variants = {}
  mock.requests = [...initialRequests]
  mock.tags = initialTags()
  mock.specs = {}
  mock.drawings = {}
  mock.others = {}
  mock.checks = {}
  mock.regions = {}
  mock.decisions = {}
  resetMaterialMock()
  resetModelMock()
  resetLookMock()
  resetSoundMock()
}

// Matched as paths, so they answer whatever origin and base the app runs under.
const at = (path: string) => `*${path}`

/** The endpoints, as the server's paths (src/etch/server/app.py; the same keys as api.generated.ts). */
export const paths = {
  health: '/api/health',
  system: '/api/system',
  settings: '/api/settings',
  pictures: '/api/pictures',
  facets: '/api/pictures/facets',
  browse: '/api/browse',
  reviewKinds: '/api/review',
  reviewQueue: '/api/review/:kind',
  reviewDecide: '/api/review/:kind/:id',
  elements: '/api/pictures/:id/elements',
  tagPicture: '/api/pictures/:id/tags',
  tagSets: '/api/tags',
  tagsSvg: '/api/tags/:id/svg',
  tagsDecide: '/api/tags/:id/:decision',
  picture: '/api/pictures/:id',
  png: '/api/pictures/:id/png',
  svg: '/api/pictures/:id/svg',
  approve: '/api/pictures/:id/approve',
  reject: '/api/pictures/:id/reject',
  decisions: '/api/pictures/:id/decisions',
  check: '/api/pictures/:id/check',
  unapprove: '/api/pictures/:id/unapprove',
  prefer: '/api/pictures/:id/prefer',
  tags: '/api/pictures/:id/tags',
  concepts: '/api/concepts',
  concept: '/api/concepts/:id',
  requests: '/api/requests',
  request: '/api/requests/:id',
} as const

const words = (text: string) => text.toLowerCase().split(/\s+/).filter(Boolean)

/** Serves `GET /api/pictures?q&status&look&category&after&limit` from a list, as library.search does: a Page with the server's own `next` cursor (the last id). */
export function picturePage(url: string, list: PictureSummary[]): PicturePage {
  const params = new URL(url).searchParams
  const after = params.get('after')
  const limit = Number(params.get('limit') ?? 40)
  const q = words(params.get('q') ?? '')
  const rest = list.filter(
    p =>
      (after === null || p.id > Number(after)) &&
      (params.get('status') === null || p.status === params.get('status')) &&
      (params.get('look') === null || p.look === params.get('look')) &&
      (params.get('category') === null || p.category === params.get('category')) &&
      q.every(w => `${p.name} ${p.category}`.toLowerCase().includes(w)),
  )
  const items = rest.slice(0, limit)
  return { items, next: rest.length > limit ? String(items[items.length - 1].id) : null, total: null }
}

/** Serves `GET /api/requests?after&limit`, newest first, `after` being the last id held. */
export function requestPage(url: string, list: RequestOut[]): RequestPage {
  const params = new URL(url).searchParams
  const after = params.get('after')
  const limit = Number(params.get('limit') ?? 20)
  const rest = after === null ? list : list.filter(r => r.id < Number(after))
  const items = rest.slice(0, limit)
  return { items, next: rest.length > limit ? String(items[items.length - 1].id) : null, total: null }
}

const answerOf = (list: PictureSummary[]) => {
  const approved = list.filter(p => p.status === 'approved')
  return (approved.find(p => p.preferred) ?? approved[0])?.id ?? null
}

const variantsOf = (id: number, list: PictureSummary[]) => {
  const [facet, values] = mock.variants[id] ?? ['', []]
  return values.map(value => ({
    facet,
    value,
    picture_id: list.find(p => p.status === 'approved' && p.picture_tags.includes(value))?.id ?? null,
  }))
}

function conceptDetail(id: number): ConceptDetail | undefined {
  const list = mock.pictures.filter(p => p.concept_id === id)
  if (list.length === 0) return undefined
  return {
    id,
    name: list[0].name,
    heading: list[0].heading,
    plural: `${list[0].name}s`,
    subject_group: list[0].subject_group,
    description: id === 1 ? 'A small domestic animal with whiskers and a tail.' : '',
    kind: 'illustration',
    also: mock.also[id] ?? [],
    words: [],
    meaning: null,
    answer_id: answerOf(list),
    variants: variantsOf(id, list),
    pictures: list.map(p => ({
      id: p.id,
      look: p.look,
      look_title: detailOf(p).look_title,
      status: p.status,
      origin: p.origin,
      picture_tags: p.picture_tags,
      preferred: p.preferred,
      shows: null,
    })),
  }
}

/** Serves `GET /api/concepts?q&show&after&limit`, by name, as concepts.page does. */
export function conceptPage(url: string, pictures: PictureSummary[]) {
  const params = new URL(url).searchParams
  const groups = Map.groupBy(pictures, p => p.concept_id)
  const all: ConceptSummary[] = [...groups].map(([id, list]) => ({
    id,
    name: list[0].name,
    heading: list[0].heading,
    subject_group: list[0].subject_group,
    pictures: list.length,
    approved: list.filter(p => p.status === 'approved').length,
    waiting: list.filter(p => p.status === 'candidate').length,
    picture_id: answerOf(list) ?? list[0].id,
  }))
  const rest = all
    .sort((a, b) => (a.name < b.name ? -1 : 1))
    .filter(
      c =>
        c.name > (params.get('after') ?? '') &&
        (params.get('show') !== 'several' || c.pictures > 1) &&
        (params.get('show') !== 'waiting' || c.waiting > 0) &&
        (params.get('show') !== 'gaps' || variantsOf(c.id, groups.get(c.id) ?? []).some(v => v.picture_id === null)) &&
        c.name.startsWith(params.get('q') ?? ''),
    )
  const limit = Number(params.get('limit'))
  const items = rest.slice(0, limit)
  return { items, next: rest.length > limit ? items[items.length - 1].name : null, total: null }
}

const refused = (detail: string, status = 400) => HttpResponse.json({ detail }, { status })
const unavailable = () => new HttpResponse(null, { status: 503, statusText: 'Service Unavailable' })
const find = (id: unknown) => mock.pictures.find(p => p.id === Number(id))
const notFound = (id: unknown) => refused(`There is no picture ${String(id)}.`, 404)

function decide(id: unknown, status: 'approved' | 'candidate' | 'rejected', note = '', reason: DecisionOut['reason'] = '') {
  const found = find(id)
  if (!found) return notFound(id)
  if (status === 'rejected' && found.status !== 'candidate') return refused('Only a waiting picture can be rejected.')
  if (status === 'approved' && !['candidate', 'approved', 'superseded'].includes(found.status)) {
    return refused('Only a waiting or superseded picture can be approved.')
  }
  const numericId = Number(id)
  if (found.status === status) return HttpResponse.json(pictureDetail(found))
  if (status === 'approved') {
    for (const old of mock.pictures.filter(
      p => p.name === found.name && p.look === found.look && p.id !== numericId && p.status === 'approved',
    )) {
      old.status = 'superseded'
      ;(mock.decisions[old.id] ??= []).push({
        picture_id: old.id,
        status: 'superseded',
        note: `Superseded by picture ${numericId}.`,
        actor: 'operator',
        created: '2026-12-20T12:00:00Z',
        reason: '',
        told: null,
        answer: '',
      })
    }
  }
  found.status = status
  ;(mock.decisions[numericId] ??= []).push({
    picture_id: numericId,
    status,
    note,
    actor: 'operator',
    created: '2026-12-20T12:00:00Z',
    reason,
    told: mock.drawings[numericId] && status !== 'candidate' ? 'sent' : null,
    answer: '',
  })
  return HttpResponse.json({ ...pictureDetail(found), decided: '2026-12-20T12:00:00Z' })
}

const historyFor = (id: unknown) => mock.decisions[Number(id)] ?? []

const unclearCheck = (id: number): CheckOut => ({
  picture_id: id,
  model: 'clip-vit-bigg',
  verdict: 'unclear',
  best_concept: 'cat',
  best_score: 0.6,
  own_score: null,
  own_rank: null,
  nearest_picture_id: null,
  nearest_similarity: null,
})

function pictureDetail(p: (typeof mock.pictures)[number]) {
  const spec = mock.specs[p.id] ?? null
  return {
    ...detailOf(p),
    spec,
    spec_version: spec ? 1 : null,
    regions: mock.regions[p.id] ?? null,
    drawing: mock.drawings[p.id] ?? null,
    others: mock.others[p.id] ?? [],
    decided: historyFor(p.id).at(-1)?.created ?? null,
  }
}

/** One pixel of PNG, enough for an <img> to load in a browser; the mock does not draw. */
const PIXEL = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='), c =>
  c.charCodeAt(0),
)

export const handlers = [
  ...lookHandlers,
  ...materialHandlers,
  ...modelHandlers,
  ...soundHandlers,
  http.get(at(paths.health), () => HttpResponse.json({ ok: true, version: systemStatus.version, commit: systemStatus.commit })),
  http.get(at(paths.system), () =>
    HttpResponse.json({
      ...systemStatus,
      pictures: mock.pictures.length,
      approved: mock.pictures.filter(p => p.status === 'approved').length,
      requests: mock.requests.length,
    }),
  ),
  http.get(at(paths.settings), () => HttpResponse.json(mock.settings)),
  http.put(at(paths.settings), async ({ request }) => {
    const body = (await request.json()) as Partial<Settings>
    if (!(body.default_look ?? '').trim()) return refused('default_look: must not be empty')
    mock.settings = { ...mock.settings, ...body }
    return HttpResponse.json(mock.settings)
  }),
  http.get(at(paths.facets), () => HttpResponse.json(facetsOf(mock.pictures))),
  http.get(at(paths.browse), ({ request }) => {
    const query = new URL(request.url).searchParams
    // The models' tree counts the models the grid under it can list: the approved ones.
    const approved = <T extends { status: string }>(all: T[]) => all.filter(a => a.status === 'approved')
    const kind = query.get('kind')
    const list =
      kind === 'models'
        ? approved(modelMock.models)
        : kind === 'materials'
          ? approved(materialMock.items)
          : kind === 'sounds'
            ? approved(soundMock.sounds)
            : mock.pictures
    return HttpResponse.json(browseOf(query, list))
  }),
  http.get(at(paths.reviewKinds), () =>
    HttpResponse.json([
      { kind: 'pictures', label: 'Pictures', waiting: mock.pictures.filter(p => p.status === 'candidate').length },
      { kind: 'parts', label: 'Moving parts', waiting: mock.tags.filter(t => t.status === 'candidate').length },
      { kind: 'animations', label: 'Animations', waiting: 0 },
      { kind: 'models', label: '3D models', waiting: 0 },
      { kind: 'sounds', label: 'Sounds', waiting: 0 },
    ]),
  ),
  http.get(at(paths.reviewQueue), ({ params }) => {
    const items = (params.kind === 'parts' ? mock.tags : [])
      .filter(t => t.status === 'candidate')
      .map(t => ({
        id: t.id,
        title: `Parts of picture ${t.picture_id}`,
        detail: `Proposed by ${t.source}.`,
        preview: 'image',
        src: `/api/tags/${t.id}/svg`,
        link: `/pictures/${t.picture_id}/parts`,
      }))
    return HttpResponse.json({ items, next: null, total: null })
  }),
  http.post(at(paths.reviewDecide), async ({ request, params }) => {
    const { action } = (await request.json()) as { action: 'approve' | 'reject' }
    const found = mock.tags.find(t => t.id === Number(params.id))
    if (found) found.status = action === 'approve' ? 'approved' : 'rejected'
    return new HttpResponse(null, { status: 204 })
  }),
  http.get(at(paths.pictures), ({ request }) => HttpResponse.json(picturePage(request.url, mock.pictures))),
  http.get(at(paths.elements), () => HttpResponse.json({ view_box: '0 0 64 64', elements: [] })),
  http.get(at(paths.tagSets), ({ request }) => {
    const picture = Number(new URL(request.url).searchParams.get('picture_id'))
    return HttpResponse.json(mock.tags.filter(t => t.picture_id === picture))
  }),
  http.get(at(paths.tagsSvg), () => new HttpResponse(squareSvg('#888'), { headers: { 'Content-Type': 'image/svg+xml' } })),
  http.post(at(paths.tagPicture), async ({ request, params }) => {
    const body = (await request.json()) as Pick<TagsOut, 'tags' | 'source'>
    const made = { ...initialTags()[0]!, ...body, id: mock.tags.length + 1, picture_id: Number(params.id) }
    mock.tags = [made, ...mock.tags]
    return HttpResponse.json(made)
  }),
  http.post(at(paths.tagsDecide), ({ params }) => {
    const status = params.decision === 'approve' ? 'approved' : 'rejected'
    mock.tags = mock.tags.map(t => (t.id === Number(params.id) ? { ...t, status } : t))
    return HttpResponse.json(mock.tags.find(t => t.id === Number(params.id)))
  }),
  http.get(at(paths.png), () => new HttpResponse(PIXEL, { headers: { 'Content-Type': 'image/png' } })),
  http.get(at(paths.svg), () => new HttpResponse(squareSvg('#888'), { headers: { 'Content-Type': 'image/svg+xml' } })),
  http.post(at(paths.approve), ({ params }) => decide(params.id, 'approved')),
  http.post(at(paths.unapprove), ({ params }) => decide(params.id, 'candidate')),
  http.post(at(paths.reject), async ({ params, request }) => {
    const body = (await request.json()) as { note?: unknown; reason?: DecisionOut['reason'] }
    if (typeof body.note !== 'string') return refused('Review note must be text.', 422)
    if (body.note.length > 500) return refused('Keep review notes to 500 characters or fewer.', 422)
    if (body.note.includes('\0')) return refused('Review notes must not contain a NUL character.')
    return decide(params.id, 'rejected', body.note, body.reason)
  }),
  http.get(at(paths.decisions), ({ params }) => {
    if (!find(params.id)) return notFound(params.id)
    return HttpResponse.json(historyFor(params.id))
  }),
  http.get(at(paths.check), ({ params }) => {
    const found = find(params.id)
    if (!found) return notFound(params.id)
    const kept = mock.checks[found.id] ?? unclearCheck(found.id)
    return HttpResponse.json(mock.checks[found.id] === null ? null : kept)
  }),
  http.post(at(paths.prefer), ({ params }) => {
    const found = find(params.id)
    if (!found) return notFound(params.id)
    if (found.status !== 'approved') return refused(`Only an approved picture can be preferred; this picture is ${found.status}.`)
    for (const p of mock.pictures) if (p.concept_id === found.concept_id) p.preferred = p === found
    return HttpResponse.json(conceptDetail(found.concept_id))
  }),
  http.put(at(paths.tags), async ({ params, request }) => {
    const found = find(params.id)
    if (!found) return notFound(params.id)
    const { tags } = (await request.json()) as { tags: string[] }
    const clean = tags
      .map(t => t.trim().toLowerCase().replaceAll(' ', '-'))
      .filter(Boolean)
      .sort()
    const bad = clean.find(t => !/^[a-z0-9-]+$/.test(t))
    if (bad) return refused(`A tag is letters, digits and hyphens, at most 30 characters; not '${bad}'.`)
    const clash = mock.pictures.find(
      p =>
        p !== found &&
        p.concept_id === found.concept_id &&
        p.look === found.look &&
        p.status === 'approved' &&
        found.status === 'approved' &&
        p.picture_tags.join(' ') === clean.join(' '),
    )
    if (clash) return refused(`Picture ${clash.id} is already the approved ${found.look} picture with those tags.`)
    found.picture_tags = clean
    return HttpResponse.json(conceptDetail(found.concept_id))
  }),
  http.get(at(paths.concepts), ({ request }) => HttpResponse.json(conceptPage(request.url, mock.pictures))),
  http.get(at(paths.concept), ({ params }) => {
    const found = conceptDetail(Number(params.id))
    return found ? HttpResponse.json(found) : refused(`There is no concept ${String(params.id)}.`, 404)
  }),
  http.get(at(paths.picture), ({ params }) => {
    const found = find(params.id)
    return found ? HttpResponse.json(pictureDetail(found)) : notFound(params.id)
  }),
  http.get(at(paths.requests), ({ request }) => HttpResponse.json(requestPage(request.url, mock.requests))),
  http.post(at(paths.requests), async ({ request }) => {
    const b = (await request.json()) as {
      name?: string
      audience?: string | null
      note?: string
      spec?: RequestOut['spec']
    }
    const name = (b.name ?? '').trim()
    if (!name) return refused('Say what the picture should show.')
    if (name.length > 120) return refused(`Use at most 120 characters for the name; this is ${name.length}.`)
    const match = mock.pictures.find(p => p.name === name.toLowerCase())
    const entry: RequestOut = {
      id: Math.max(0, ...mock.requests.map(r => r.id)) + 1,
      name,
      audience: b.audience ?? null,
      note: b.note ?? '',
      created: '2026-12-20T12:30:00Z',
      state: match ? (match.status === 'approved' ? 'answered' : 'unapproved') : 'open',
      picture_id: match?.status === 'approved' ? match.id : null,
      spec: b.spec ?? null,
    }
    mock.requests = [entry, ...mock.requests]
    return HttpResponse.json(entry)
  }),
  http.delete(at(paths.request), ({ params }) => {
    const found = mock.requests.find(r => r.id === Number(params.id))
    if (!found) return refused(`There is no request ${String(params.id)}.`, 404)
    mock.requests = mock.requests.filter(r => r !== found)
    return HttpResponse.json(found)
  }),
]

// States. A request that never answers is "loading"; 503 is a server that is down. The app's query
// client retries once, so an error shows after about a second (tests turn retries off).

export const picturesLoading = http.get(at(paths.pictures), () => delay('infinite'))
export const picturesEmpty = http.get(at(paths.pictures), () => HttpResponse.json({ items: [], next: null, total: null }))
export const picturesError = http.get(at(paths.pictures), unavailable)
/** 130 pictures, three pages of 48. */
export const picturesLong = [
  http.get(at(paths.pictures), ({ request }) => HttpResponse.json(picturePage(request.url, longLibrary))),
  http.get(at(paths.facets), () => HttpResponse.json(facetsOf(longLibrary))),
]
/** The first page arrives; every page after it fails, so the list shows its Try again row. */
export const picturesLaterPageError = http.get(at(paths.pictures), ({ request }) =>
  new URL(request.url).searchParams.has('after') ? unavailable() : HttpResponse.json(picturePage(request.url, longLibrary)),
)
export const conceptsEmpty = http.get(at(paths.concepts), () => HttpResponse.json({ items: [], next: null, total: null }))
export const conceptsError = http.get(at(paths.concepts), unavailable)
export const conceptsLong = http.get(at(paths.concepts), ({ request }) => HttpResponse.json(conceptPage(request.url, longLibrary)))
export const conceptError = http.get(at(paths.concept), unavailable)
export const preferFails = http.post(at(paths.prefer), unavailable)
export const facetsError = http.get(at(paths.facets), unavailable)
export const pictureLoading = http.get(at(paths.picture), () => delay('infinite'))
export const pictureError = http.get(at(paths.picture), unavailable)
export const decisionsError = http.get(at(paths.decisions), unavailable)
export const approveFails = http.post(at(paths.approve), unavailable)
export const unapproveFails = http.post(at(paths.unapprove), unavailable)
export const rejectFails = http.post(at(paths.reject), unavailable)

export const requestsLoading = http.get(at(paths.requests), () => delay('infinite'))
export const requestsEmpty = http.get(at(paths.requests), () => HttpResponse.json({ items: [], next: null, total: null }))
export const requestsError = http.get(at(paths.requests), unavailable)
export const askFails = http.post(at(paths.requests), unavailable)
export const removeFails = http.delete(at(paths.request), unavailable)

export const systemLoading = http.get(at(paths.system), () => delay('infinite'))
export const systemError = http.get(at(paths.system), unavailable)
export const systemNearlyFull = http.get(at(paths.system), () => HttpResponse.json(nearlyFull))

export const settingsLoading = http.get(at(paths.settings), () => delay('infinite'))
export const settingsError = http.get(at(paths.settings), unavailable)
export const saveSettingsFails = http.put(at(paths.settings), unavailable)
/** A server installed from a wheel (no source commit) whose home folder's disk could not be read. */
export const systemUnread = http.get(at(paths.system), () => HttpResponse.json({ ...systemStatus, commit: null, folders: [] }))
