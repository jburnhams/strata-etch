// The sounds half of the mock server (../handlers.ts): serves every `/api/sounds*` and `/api/sound-requests*`
// endpoint for jsdom tests, Storybook and the visual suite, keeping state in `soundMock`.
import { delay, HttpResponse, http } from 'msw'
import type { SoundDecisionOut, SoundPage, SoundRequestOut, SoundRequestPage, SoundSummary } from '../../sounds'
import {
  initialSoundDecisions,
  initialSoundRequests,
  initialSounds,
  longSounds,
  SILENT_WAV,
  soundActions,
  soundDetailOf,
  soundFacetsOf,
} from './fixtures'

/** Mutable mock state; writes mutate these collections until `resetSoundMock` runs. */
export const soundMock = {
  sounds: initialSounds.map(s => ({ ...s, tags: [...s.tags] })) as SoundSummary[],
  decisions: structuredClone(initialSoundDecisions) as Record<number, SoundDecisionOut[]>,
  requests: initialSoundRequests.map(r => ({ ...r, tags: [...r.tags] })) as SoundRequestOut[],
}

export function resetSoundMock() {
  soundMock.sounds = initialSounds.map(s => ({ ...s, tags: [...s.tags] }))
  soundMock.decisions = structuredClone(initialSoundDecisions)
  soundMock.requests = initialSoundRequests.map(r => ({ ...r, tags: [...r.tags] }))
}

const at = (path: string) => `*${path}`

export const soundPaths = {
  actions: '/api/sounds/actions',
  facets: '/api/sounds/facets',
  sounds: '/api/sounds',
  wav: '/api/sounds/:id.wav',
  sound: '/api/sounds/:id',
  decisions: '/api/sounds/:id/decisions',
  approve: '/api/sounds/:id/approve',
  reject: '/api/sounds/:id/reject',
  reopen: '/api/sounds/:id/reopen',
  prefer: '/api/sounds/:id/prefer',
  tags: '/api/sounds/:id/tags',
  requests: '/api/sound-requests',
  request: '/api/sound-requests/:id',
} as const

const refused = (detail: string, status = 400) => HttpResponse.json({ detail }, { status })
const down = () => new HttpResponse(null, { status: 503, statusText: 'Service Unavailable' })
const find = (id: unknown) => soundMock.sounds.find(s => s.id === Number(id))
const notFound = (id: unknown) => refused(`There is no sound ${String(id)}.`, 404)

/** Filters and pages sounds ascending by id, matching `sounds.page`. */
export function soundPage(url: string, list: SoundSummary[]): SoundPage {
  const params = new URL(url).searchParams
  const q = (params.get('q') ?? '').toLowerCase().split(/\s+/).filter(Boolean)
  const action = params.get('action') ?? ''
  const family = params.get('family') ?? ''
  const category = params.get('category') ?? ''
  const status = params.get('status')
  const assetId = params.get('asset_id')
  const after = params.get('after')
  const limit = Number(params.get('limit') ?? 60)
  const rest = list.filter(s => {
    const text = [s.name, s.action, s.family, s.category, s.clip, ...s.tags].join(' ').toLowerCase()
    return (
      (after === null || s.id > Number(after)) &&
      (status === null || s.status === status) &&
      (!action || s.action === action) &&
      (!family || s.family === family) &&
      (!category || s.category === category) &&
      (assetId === null || s.asset_id === Number(assetId)) &&
      q.every(w => text.includes(w))
    )
  })
  const items = rest.slice(0, limit)
  return { items, next: rest.length > limit ? String(items[items.length - 1].id) : null, total: null }
}

/** Pages sound requests newest first by id. */
export function soundRequestPage(url: string, list: SoundRequestOut[]): SoundRequestPage {
  const params = new URL(url).searchParams
  const after = params.get('after')
  const limit = Number(params.get('limit') ?? 20)
  const rest = after === null ? list : list.filter(r => r.id < Number(after))
  const items = rest.slice(0, limit)
  return { items, next: rest.length > limit ? String(items[items.length - 1].id) : null, total: null }
}

function recordDecision(s: SoundSummary, status: SoundSummary['status'], reason = '', note = '') {
  s.status = status
  ;(soundMock.decisions[s.id] ??= []).push({ status, actor: 'operator', reason, note, created: '2026-12-20T12:00:00Z' })
}

function decideSound(id: unknown, status: 'approved' | 'rejected' | 'candidate', reason = '', note = '') {
  const found = find(id)
  if (!found) return notFound(id)
  if (status === 'rejected' && found.status !== 'candidate') return refused('Only a waiting sound can be rejected.')
  if (status === 'approved' && found.status === 'rejected') return refused('Reopen a rejected sound before approving it.')
  if (status !== 'approved') found.preferred = false
  recordDecision(found, status, reason, note)
  return HttpResponse.json(soundDetailOf(found, soundMock.sounds, soundMock.decisions))
}

export const soundHandlers = [
  http.get(at(soundPaths.actions), ({ request }) => {
    const family = new URL(request.url).searchParams.get('family') ?? ''
    return HttpResponse.json(soundActions.filter(a => !family || a.family === family))
  }),
  http.get(at(soundPaths.facets), () => HttpResponse.json(soundFacetsOf(soundMock.sounds))),
  http.get(at(soundPaths.sounds), ({ request }) => HttpResponse.json(soundPage(request.url, soundMock.sounds))),
  http.get(at(soundPaths.wav), () => new HttpResponse(SILENT_WAV, { headers: { 'Content-Type': 'audio/wav' } })),
  http.get(at(soundPaths.decisions), ({ params }) => {
    if (!find(params.id)) return notFound(params.id)
    return HttpResponse.json(soundMock.decisions[Number(params.id)] ?? [])
  }),
  http.post(at(soundPaths.approve), async ({ params, request }) => {
    const body = ((await request.json().catch(() => ({}))) as { note?: string }) ?? {}
    return decideSound(params.id, 'approved', '', body.note ?? '')
  }),
  http.post(at(soundPaths.reject), async ({ params, request }) => {
    const body = ((await request.json().catch(() => ({}))) as { reason?: string; note?: string }) ?? {}
    return decideSound(params.id, 'rejected', body.reason ?? '', body.note ?? '')
  }),
  http.post(at(soundPaths.reopen), async ({ params, request }) => {
    const body = ((await request.json().catch(() => ({}))) as { note?: string }) ?? {}
    return decideSound(params.id, 'candidate', '', body.note ?? '')
  }),
  http.post(at(soundPaths.prefer), ({ params }) => {
    const found = find(params.id)
    if (!found) return notFound(params.id)
    if (found.status !== 'approved') return refused(`Only an approved sound can be preferred; this one is ${found.status}.`)
    for (const s of soundMock.sounds) {
      if (s.concept_id === found.concept_id && s.action === found.action && s.asset_id === found.asset_id && s.clip === found.clip) {
        s.preferred = s === found
      }
    }
    return HttpResponse.json(soundDetailOf(found, soundMock.sounds, soundMock.decisions))
  }),
  http.put(at(soundPaths.tags), async ({ params, request }) => {
    const found = find(params.id)
    if (!found) return notFound(params.id)
    const { tags } = (await request.json()) as { tags: string[] }
    const clean = [...new Set(tags.map(t => t.trim().toLowerCase().replaceAll(' ', '-')).filter(Boolean))].sort()
    const bad = clean.find(t => !/^[a-z0-9-]+$/.test(t))
    if (bad) return refused(`A tag is letters, digits and hyphens, at most 30 characters; not '${bad}'.`)
    found.tags = clean
    return HttpResponse.json(soundDetailOf(found, soundMock.sounds, soundMock.decisions))
  }),
  http.get(at(soundPaths.sound), ({ params }) => {
    const found = find(params.id)
    return found ? HttpResponse.json(soundDetailOf(found, soundMock.sounds, soundMock.decisions)) : notFound(params.id)
  }),
  http.get(at(soundPaths.requests), ({ request }) => HttpResponse.json(soundRequestPage(request.url, soundMock.requests))),
  http.post(at(soundPaths.requests), async ({ request }) => {
    const b = (await request.json()) as { name?: string; action?: string; clip?: string; tags?: string[]; note?: string }
    const name = (b.name ?? '').trim()
    const action = (b.action ?? '').trim()
    if (!name) return refused('Say which thing needs a sound.')
    if (!action) return refused('Choose a sound action.')
    const match = soundMock.sounds.find(s => s.name === name.toLowerCase() && s.action === action.toLowerCase())
    const entry: SoundRequestOut = {
      id: Math.max(0, ...soundMock.requests.map(r => r.id)) + 1,
      name,
      action,
      asset_id: null,
      clip: (b.clip ?? '').trim(),
      tags: (b.tags ?? []).map(t => t.trim()).filter(Boolean),
      note: (b.note ?? '').trim(),
      created: '2026-12-20T12:30:00Z',
      state: match ? (match.status === 'approved' ? 'answered' : 'unapproved') : 'open',
      sound_id: match?.status === 'approved' ? match.id : null,
    }
    soundMock.requests = [entry, ...soundMock.requests]
    return HttpResponse.json(entry)
  }),
  http.delete(at(soundPaths.request), ({ params }) => {
    const found = soundMock.requests.find(r => r.id === Number(params.id))
    if (!found) return refused(`There is no sound request ${String(params.id)}.`, 404)
    soundMock.requests = soundMock.requests.filter(r => r !== found)
    return HttpResponse.json(found)
  }),
]

export const soundsLoading = http.get(at(soundPaths.sounds), () => delay('infinite'))
export const soundsEmpty = [
  http.get(at(soundPaths.facets), () => HttpResponse.json(soundFacetsOf([]))),
  http.get(at(soundPaths.sounds), () => HttpResponse.json({ items: [], next: null, total: null })),
]
export const soundsError = http.get(at(soundPaths.sounds), down)
export const soundsLong = [
  http.get(at(soundPaths.facets), () => HttpResponse.json(soundFacetsOf(longSounds))),
  http.get(at(soundPaths.sounds), ({ request }) => HttpResponse.json(soundPage(request.url, longSounds))),
]
export const soundLoading = http.get(at(soundPaths.sound), () => delay('infinite'))
export const soundError = http.get(at(soundPaths.sound), down)
export const soundApproveFails = http.post(at(soundPaths.approve), down)
export const soundRejectFails = http.post(at(soundPaths.reject), down)
export const soundReopenFails = http.post(at(soundPaths.reopen), down)
export const soundPreferFails = http.post(at(soundPaths.prefer), down)
export const soundRequestsLoading = http.get(at(soundPaths.requests), () => delay('infinite'))
export const soundRequestsEmpty = http.get(at(soundPaths.requests), () => HttpResponse.json({ items: [], next: null, total: null }))
export const soundRequestsError = http.get(at(soundPaths.requests), down)
export const soundRequestAskFails = http.post(at(soundPaths.requests), down)
export const soundRequestRemoveFails = http.delete(at(soundPaths.request), down)
