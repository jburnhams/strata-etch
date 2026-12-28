// The materials' half of the mock server (../handlers.ts): MSW handlers for the Materials Library, detail page,
// decisions, textured PNG/GLB swatches, and prepared WebGPU viewer scenes.
import { delay, HttpResponse, http } from 'msw'
import type { MaterialAction, MaterialDetail, MaterialFacets, MaterialOffer, MaterialPage, MaterialStatus } from '../../materials'

const INITIAL: MaterialDetail[] = [
  {
    id: 1,
    concept_id: 901,
    name: 'brick',
    family: 'stone',
    colour: '#a4503a',
    metallic: 0,
    roughness: 0.9,
    status: 'approved',
    textured: true,
    recipe: 'procedural:brick',
    backend: 'procedural',
    variant: '',
    credit: null,
    created_at: '2026-12-27T10:00:00Z',
  },
  {
    id: 2,
    concept_id: 902,
    name: 'oak',
    family: 'wood',
    colour: '#b58a55',
    metallic: 0,
    roughness: 0.6,
    status: 'approved',
    textured: true,
    recipe: 'composites.wood_planks:wood_planks_brown_preset',
    backend: 'infinigen',
    variant: '',
    credit: null,
    created_at: '2026-12-26T10:00:00Z',
  },
  {
    id: 3,
    concept_id: 903,
    name: 'asphalt',
    family: 'stone',
    colour: '#3b3d40',
    metallic: 0,
    roughness: 0.92,
    status: 'candidate',
    textured: true,
    recipe: 'procedural:asphalt',
    backend: 'procedural',
    variant: '',
    credit: null,
    created_at: '2026-12-27T12:00:00Z',
  },
  {
    id: 4,
    concept_id: 904,
    name: 'plain metal',
    family: 'metal',
    colour: '#8c929a',
    metallic: 1,
    roughness: 0.35,
    status: 'rejected',
    textured: false,
    recipe: null,
    backend: 'plain',
    variant: '',
    credit: null,
    created_at: '2026-12-25T10:00:00Z',
  },
]

export const materialMock = { items: INITIAL.map(m => ({ ...m })) }

export function resetMaterialMock() {
  materialMock.items = INITIAL.map(m => ({ ...m }))
}

const at = (path: string) => `*${path}`
const down = () => new HttpResponse(null, { status: 503, statusText: 'Service Unavailable' })
const refused = (detail: string, status = 404) => HttpResponse.json({ detail }, { status })

// 1x1 PNG
const PIXEL = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkqK+vBwADhgGAWjR9awAAAABJRU5ErkJggg=='), c =>
  c.charCodeAt(0),
)

const toOffer = ({ recipe: _r, backend: _b, created_at: _c, credit: _d, ...offer }: MaterialDetail): MaterialOffer => offer

function facetsOf(list: MaterialDetail[]): MaterialFacets {
  const familiesByStatus: Record<string, Record<string, number>> = { approved: {}, candidate: {}, rejected: {} }
  const statuses: Record<string, number> = { approved: 0, candidate: 0, rejected: 0 }
  let materials = 0
  let textured = 0
  let waiting = 0
  for (const m of list) {
    statuses[m.status] = (statuses[m.status] ?? 0) + 1
    const byFamily = (familiesByStatus[m.status] ??= {})
    byFamily[m.family] = (byFamily[m.family] ?? 0) + 1
    if (m.status === 'approved') {
      materials += 1
      if (m.textured) textured += 1
    } else if (m.status === 'candidate') {
      waiting += 1
    }
  }
  return { materials, textured, waiting, families: familiesByStatus.approved ?? {}, families_by_status: familiesByStatus, statuses }
}

function pageOf(url: string, list: MaterialDetail[]): MaterialPage {
  const p = new URL(url).searchParams
  const status = (p.get('status') as MaterialStatus | null) ?? 'approved'
  const family = (p.get('family') ?? '').toLowerCase()
  const words = (p.get('q') ?? '').toLowerCase().split(/\s+/).filter(Boolean)
  const after = Number(p.get('after') ?? 0)
  const limit = Number(p.get('limit') ?? 48)
  const found = list.filter(
    m =>
      m.status === status &&
      (!family || m.family.toLowerCase() === family) &&
      words.every(w => `${m.name} ${m.family} ${m.recipe ?? ''}`.toLowerCase().includes(w)) &&
      m.id > after,
  )
  const items = found.slice(0, limit).map(toOffer)
  return { items, next: found.length > limit ? String(items[items.length - 1]!.id) : null, total: null }
}

const find = (id: unknown) => materialMock.items.find(m => m.id === Number(id))

const viewed = (id: string) => ({
  scene: `/api/v1/materials/${id}/scene.json`,
  data: `/api/v1/materials/${id}/scene.bin`,
  light_scene: `/api/v1/materials/${id}/scene.json?detail=light`,
  light_data: `/api/v1/materials/${id}/scene.bin?detail=light`,
})

export const materialHandlers = [
  http.get(at('/api/materials/facets'), () => HttpResponse.json(facetsOf(materialMock.items))),
  http.get(at('/api/materials'), ({ request }) => HttpResponse.json(pageOf(request.url, materialMock.items))),
  http.get(at('/api/v1/materials'), () => HttpResponse.json(materialMock.items.filter(m => m.status === 'approved').map(toOffer))),
  http.get(at('/api/materials/:id/swatch.png'), ({ params }) =>
    find(params.id)
      ? new HttpResponse(PIXEL, { headers: { 'Content-Type': 'image/png' } })
      : refused(`There is no material look ${String(params.id)}.`),
  ),
  http.get(at('/api/materials/:id/swatch.glb'), ({ params }) =>
    find(params.id)
      ? new HttpResponse(new Uint8Array([103, 108, 84, 70]), { headers: { 'Content-Type': 'model/gltf-binary' } })
      : refused(`There is no material look ${String(params.id)}.`),
  ),
  http.get(at('/api/v1/materials/:id/viewed'), ({ params }) =>
    find(params.id) ? HttpResponse.json(viewed(String(params.id))) : refused(`There is no material look ${String(params.id)}.`),
  ),
  http.get(at('/api/materials/:id'), ({ params }) => {
    const m = find(params.id)
    return m ? HttpResponse.json(m) : refused(`There is no material look ${String(params.id)}.`)
  }),
  http.post(at('/api/materials/:id/decision'), async ({ params, request }) => {
    const m = find(params.id)
    if (!m) return refused(`There is no material look ${String(params.id)}.`)
    const { action } = (await request.json()) as { action: MaterialAction }
    const status: MaterialStatus = action === 'approve' ? 'approved' : action === 'reject' ? 'rejected' : 'candidate'
    materialMock.items = materialMock.items.map(o => (o.id === m.id ? { ...o, status } : o))
    return HttpResponse.json(find(m.id))
  }),
]

export const materialsLoading = http.get(at('/api/materials'), () => delay('infinite'))
export const materialsError = http.get(at('/api/materials'), down)
export const materialsEmpty = [
  http.get(at('/api/materials/facets'), () => HttpResponse.json(facetsOf([]))),
  http.get(at('/api/materials'), () => HttpResponse.json(pageOf('http://x/', []))),
]
export const materialLoading = http.get(at('/api/materials/:id'), () => delay('infinite'))
export const materialError = http.get(at('/api/materials/:id'), down)
export const materialDecisionFails = http.post(at('/api/materials/:id/decision'), down)
const longMaterials: MaterialDetail[] = Array.from({ length: 50 }, (_, i) => ({
  ...INITIAL[0]!,
  id: i + 1,
  concept_id: 1000 + i,
  name: `material ${i + 1}`,
}))
export const materialsLong = [
  http.get(at('/api/materials/facets'), () => HttpResponse.json(facetsOf(longMaterials))),
  http.get(at('/api/materials'), ({ request }) => HttpResponse.json(pageOf(request.url, longMaterials))),
]
