// What the model screens share: the server's model types (from api.generated.ts, as api.ts has the pictures'), their query
// keys, and the addresses of a model's files. Apart from api.ts because pictures have helpers of the same names.
import type { Schema } from './api.generated'
import { api } from './api'

export type ModelSummary = Schema<'ModelSummary'>
export type ModelDetail = Schema<'ModelDetail'>
export type ModelPage = Schema<'Page_ModelSummary_'>
export type Facets = Schema<'ModelFacets'>
export type Candidate = Schema<'Candidate'>
export type Contested = Schema<'Contested'>
export type Level = Schema<'LevelOut'>['level']
export type Status = ModelSummary['status']
export type Action = Schema<'ModelDecisionIn'>['action']

/** The query keys the model screens share, so a write can invalidate every read it changes. */
export const keys = {
  models: ['models'],
  facets: ['models', 'facets'],
  model: (id: number) => ['models', 'one', id],
  candidates: (id: number) => ['models', 'candidates', id],
  contested: ['models', 'contested'],
} as const

/** `path?key=value`, leaving out what is the server's default. */
function withQuery(path: string, asked: Record<string, string>): string {
  const query = Object.entries(asked)
    .filter(([, value]) => value)
    .map(([key, value]) => `${key}=${encodeURIComponent(value)}`)
  return query.length ? `${path}?${query.join('&')}` : path
}

// What the server does when no level is asked for: a file is sent medium, for viewing; an export is made from the full one.
const fileDetail = (level: Level) => (level === 'medium' ? '' : level)
const exportDetail = (level: Level) => (level === 'full' ? '' : level)

/** A model's file and its picture: the bytes behind an id never change, so the browser may keep both. */
export const soundUrl = (id: number) => api.url(`/api/sounds/${id}.wav`)
export const glbUrl = (id: number, level: Level = 'medium') =>
  api.url(withQuery(`/api/models/${id}/model.glb`, { detail: fileDetail(level) }))
export const stillUrl = (id: number, look: Look = 'standard', level: Level = 'full') =>
  api.url(withQuery(`/api/models/${id}/still.png`, { look: look === 'standard' ? '' : look, detail: exportDetail(level) }))

/** How much of a model to have: all of it, or a copy with fewer triangles. */
export const levels = [
  { value: 'full', label: 'Full' },
  { value: 'medium', label: 'Medium' },
  { value: 'low', label: 'Low' },
] as const

/** The ways a model is drawn, in the viewer and as a picture. The first is the one a page opens on. */
export const looks = [
  { value: 'standard', label: 'Standard' },
  { value: 'realistic', label: 'Realistic' },
  { value: 'toon', label: 'Toon' },
  { value: 'flat', label: 'Flat' },
] as const
export type Look = (typeof looks)[number]['value']

export type Exported = 'player' | 'monster' | 'obj'

/** A zip of a model as another program's files: a Quake 2 player or monster, or OBJ. */
export const exportUrl = (id: number, as: Exported, level: Level = 'full') =>
  api.url(
    withQuery(`/api/models/${id}/export`, {
      format: as === 'obj' ? 'obj' : 'md2',
      kind: as === 'obj' ? '' : as,
      detail: exportDetail(level),
    }),
  )

/** The path another app asks for this model by: its name, and its variant when it has one. */
export function namedPath(m: Pick<ModelSummary, 'name' | 'variant'>): string {
  return withQuery(`/api/v1/models/${encodeURIComponent(m.name)}/model.glb`, { variant: m.variant })
}

/** "carrot, chopped": what a model is, in one line. */
export const fullName = (m: Pick<ModelSummary, 'name' | 'variant'>) => (m.variant ? `${m.name}, ${m.variant}` : m.name)

export const statusWords: Record<Status, string> = {
  approved: 'Approved',
  candidate: 'Waiting for a decision',
  rejected: 'Rejected',
  superseded: 'Replaced by a newer version',
}
