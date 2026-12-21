// The mock server: MSW handlers for every endpoint the app calls, answering like a healthy server.
// One set serves the jsdom tests (Node, tests/utils/server.ts), Storybook (a service worker,
// .storybook/preview.tsx) and the visual suite (Node, strata-visual.config.ts), so the app's real
// fetch, query and DataView code runs in all three and nothing is a module mock.
//
// The named handlers below each replace one route to put a test, story or screenshot into another
// state: `server.use(picturesError)` in a test, `msw.use(picturesError)` in a story's beforeEach,
// `states: { error: [picturesError] }` in the visual config.
import { delay, HttpResponse, http } from 'msw'
import type { PicturePage, PictureSummary, RequestOut, RequestPage, Settings } from '../api'
import {
  defaultSettings,
  detailOf,
  facetsOf,
  initialPictures,
  initialRequests,
  longLibrary,
  squareSvg,
  systemNearlyFull as nearlyFull,
  systemStatus,
} from './fixtures'

/** What the mock server holds. Writes change it, so a test can approve a picture and see it listed. */
export const mock = {
  settings: { ...defaultSettings } as Settings,
  pictures: [...initialPictures] as PictureSummary[],
  requests: [...initialRequests] as RequestOut[],
}

/** Back to the healthy state: call between tests and stories. */
export function resetMock() {
  mock.settings = { ...defaultSettings }
  mock.pictures = [...initialPictures]
  mock.requests = [...initialRequests]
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
  picture: '/api/pictures/:id',
  png: '/api/pictures/:id/png',
  svg: '/api/pictures/:id/svg',
  approve: '/api/pictures/:id/approve',
  unapprove: '/api/pictures/:id/unapprove',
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

const refused = (detail: string, status = 400) => HttpResponse.json({ detail }, { status })
const unavailable = () => new HttpResponse(null, { status: 503, statusText: 'Service Unavailable' })
const find = (id: unknown) => mock.pictures.find(p => p.id === Number(id))
const notFound = (id: unknown) => refused(`There is no picture ${String(id)}.`, 404)

function decide(id: unknown, status: 'approved' | 'candidate') {
  const found = find(id)
  if (!found) return notFound(id)
  const next = { ...found, status }
  mock.pictures = mock.pictures.map(p => (p === found ? next : p))
  return HttpResponse.json({ ...detailOf(next), decided: '2026-12-20T12:00:00Z' })
}

/** One pixel of PNG, enough for an <img> to load in a browser; the mock does not draw. */
const PIXEL = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=='), c =>
  c.charCodeAt(0),
)

export const handlers = [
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
  http.get(at(paths.pictures), ({ request }) => HttpResponse.json(picturePage(request.url, mock.pictures))),
  http.get(at(paths.png), () => new HttpResponse(PIXEL, { headers: { 'Content-Type': 'image/png' } })),
  http.get(at(paths.svg), () => new HttpResponse(squareSvg('#888'), { headers: { 'Content-Type': 'image/svg+xml' } })),
  http.post(at(paths.approve), ({ params }) => decide(params.id, 'approved')),
  http.post(at(paths.unapprove), ({ params }) => decide(params.id, 'candidate')),
  http.get(at(paths.picture), ({ params }) => {
    const found = find(params.id)
    return found ? HttpResponse.json(detailOf(found)) : notFound(params.id)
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
export const facetsError = http.get(at(paths.facets), unavailable)
export const pictureLoading = http.get(at(paths.picture), () => delay('infinite'))
export const pictureError = http.get(at(paths.picture), unavailable)
export const approveFails = http.post(at(paths.approve), unavailable)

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
