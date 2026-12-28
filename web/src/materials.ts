// What the Materials Library, Material detail screen, and Review queue share about materials: types from
// api.generated.ts, query keys, file addresses, and plain-language labels.
import type { Schema } from './api.generated'
import { api } from './api'

export type MaterialOffer = Schema<'Offer'>
export type MaterialDetail = Schema<'MaterialDetail'>
export type MaterialPage = Schema<'Page_Offer_'>
export type MaterialFacets = Schema<'MaterialFacets'>
export type MaterialStatus = MaterialDetail['status']
export type MaterialAction = Schema<'MaterialDecisionIn'>['action']
export type MaterialBackend = MaterialDetail['backend']

/** The query keys the material screens share, so a decision invalidates every read it changes. */
export const materialKeys = {
  materials: ['materials'],
  facets: ['materials', 'facets'],
  material: (id: number) => ['materials', 'one', id],
  viewed: (id: number) => ['materials', 'viewed', id],
} as const

/** The cached PNG swatch and sample-block GLB for one material look. */
export const materialSwatchUrl = (id: number) => api.url(`/api/materials/${id}/swatch.png`)
export const materialGlbUrl = (id: number) => api.url(`/api/materials/${id}/swatch.glb`)

/** Prepared WebGPU scene addresses for the material's sample block. */
export const materialViewedLoad = (id: number) => ({
  queryKey: materialKeys.viewed(id),
  queryFn: () => api.get('/api/v1/materials/{look_id}/viewed', { path: { look_id: id } }),
})

export const materialStatusWords: Record<MaterialStatus, string> = {
  approved: 'Approved',
  candidate: 'Waiting for a decision',
  rejected: 'Rejected',
}

export const backendWords: Record<MaterialBackend, string> = {
  procedural: 'Procedural PBR',
  infinigen: 'Infinigen shader',
  plain: 'Plain PBR factors',
  scanned: 'Scanned texture',
}

/** The library's finding: how many approved materials, how many are textured, and how many wait for review. */
export function describeMaterialLibrary(f: MaterialFacets): string {
  const total = Math.max(
    f.materials + f.waiting,
    Object.values(f.statuses).reduce((sum, n) => sum + n, 0),
  )
  if (total === 0) {
    return 'There are no materials yet. Run “etch materials load” to import the seed catalogue.'
  }
  const famCount = Object.keys(f.families).length
  const base = `${f.materials} approved across ${famCount} ${famCount === 1 ? 'family' : 'families'} (${f.textured} textured)`
  return f.waiting > 0 ? `${base}; ${f.waiting} waiting for review.` : `${base}.`
}

/** Whether apps may currently ask for this material. */
export function describeMaterial(m: Pick<MaterialDetail, 'name' | 'status' | 'textured'>): string {
  if (m.status === 'candidate') return 'No one has decided on it yet, so no app is offered it.'
  if (m.status === 'rejected') return 'It was rejected, so no app is offered it.'
  const plain = m.name.replace(/ material$/, '')
  return m.textured
    ? `Apps may ask for “${plain}” with or without a baked surface texture.`
    : `Apps may ask for “${plain}” as plain PBR factors.`
}

/** Example model endpoint query showing how apps request this material on a model. */
export function materialUsagePath(m: Pick<MaterialDetail, 'name' | 'variant' | 'textured'>): string {
  const plain = encodeURIComponent(m.variant || m.name.replace(/ material$/, ''))
  return m.textured ? `/api/v1/models/<name>/model.glb?material=${plain}&texture=512` : `/api/v1/models/<name>/model.glb?material=${plain}`
}
