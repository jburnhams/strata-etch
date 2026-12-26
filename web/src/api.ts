// The server's endpoints, typed from the server itself. `./etch openapi` writes web/openapi.json from the
// FastAPI routes, and `npm run api-types` (strata-react's strata-api-types) turns it into
// api.generated.ts, which is committed and never edited: a route or model change on the Python side
// shows up here as a type error, and CI fails a stale file on both sides (`etch openapi --check`,
// `npm run api-types:check`).
//
// Reads go through useLoad / useInfiniteLoad and writes through useAsyncAction; both call `api`, a
// createTypedApi over the generated paths, so the path, its {params}, the query, the JSON body and the
// answer are all checked. It puts the app's base before every path (the server gives every page a
// relative <base> back to its root, so the app works behind a reverse proxy at /<prefix>/), and a
// non-2xx answer throws HttpError with the server's own sentence (`detail`) as its `reason`.
import { createTypedApi } from 'strata-react'
import type { paths, Schema } from './api.generated'

export type Settings = Schema<'EtchSettings'>
export type Folder = Schema<'Folder'>
export type PictureSummary = Schema<'PictureSummary'>
export type PictureDetail = Schema<'PictureDetail'>
export type PicturePage = Schema<'Page_PictureSummary_'>
export type ConceptSummary = Schema<'ConceptSummary'>
export type ConceptPage = Schema<'Page_ConceptSummary_'>
export type ConceptDetail = Schema<'ConceptDetail'>
export type ConceptPicture = Schema<'ConceptPicture'>
export type ConceptVariant = Schema<'ConceptVariant'>
export type Facets = Schema<'Facets'>
export type ReviewItem = Schema<'ReviewItem'>
export type ReviewKind = Schema<'ReviewKind'>
/** One prior candidate acceptance can be inspected later. Footprints are supplied by the server. */
export type DecisionOut = Schema<'DecisionOut'>
/** `GET /api/pictures/{id}/check`: how a picture sits against the library (verdict, scores, nearest picture). */
export type CheckOut = Schema<'CheckOut'>
export type RequestOut = Schema<'RequestOut'>
export type RequestPage = Schema<'Page_RequestOut_'>
/** `GET /api/system`: strata-python's SystemInfo plus this app's own numbers (src/etch/system.py AppNumbers),
 *  merged into one schema by `add_system`, so nothing here is written by hand. */
export type SystemStatus = Schema<'EtchSystemInfo'>

export const api = createTypedApi<paths>()

/** The query keys the screens share, so a write can invalidate every read it changes. */
export const keys = {
  system: ['system'],
  settings: ['settings'],
  pictures: ['pictures'],
  facets: ['pictures', 'facets'],
  picture: (id: number) => ['pictures', 'one', id],
  check: (id: number) => ['pictures', 'one', id, 'check'],
  decisions: (id: number) => ['pictures', 'one', id, 'decisions'],
  concepts: ['concepts'],
  concept: (id: number) => ['concepts', 'one', id],
  requests: ['requests'],
  review: ['review'],
} as const

const statusWords: Record<string, string> = {
  approved: 'Approved',
  candidate: 'Not approved',
  rejected: 'Rejected',
  superseded: 'Superseded',
}
/** A picture's status in the app's words; a status this app does not know is shown as the server sent it. */
export const statusWord = (status: string) => statusWords[status] ?? status

export type Reason = NonNullable<DecisionOut['reason']>
// strata-agent's own words for these, so a reason reads the same wherever it was picked.
const reasonWords: Record<Reason, string> = {
  '': 'No reason given',
  incorrect: 'Something is wrong',
  unclear: 'Unclear or confusing',
  too_hard: 'Too hard',
  too_easy: 'Too easy',
  looks_wrong: 'Looks wrong',
  off_brief: 'Not what was asked for',
  not_needed: 'Not needed',
  other: 'Something else',
}
/** The quick reasons for a rejection, in the order they are offered. */
export const reasons = Object.keys(reasonWords) as Reason[]
export const reasonWord = (reason: Reason) => reasonWords[reason]

const stateWords: Record<string, string> = {
  answered: 'Answered',
  unapproved: 'A picture exists, not approved yet',
  open: 'No picture yet',
}
/** What a request's state means, in the words a person would use. */
export const stateWord = (state: string) => stateWords[state] ?? state

/** `null` for a blank value, which the property list prints as the missing mark. */
export const orMissing = (value: string) => value.trim() || null

/** The server's limits (src/etch/requests.py), checked here too so a person sees the reason before
 *  sending. The server refuses with the same sentence, which reaches the field as the error's reason. */
export const limits = { name: 120, note: 300 } as const

/** What is wrong with a request's name or note, in the server's words, or undefined when it can be sent. */
export function requestProblem(field: 'name' | 'note', value: string): string | undefined {
  if (field === 'name' && !value.trim()) return 'Say what the picture should show.'
  const max = limits[field]
  const length = value.trim().length
  return length > max ? `Use at most ${max} characters for the ${field}; this is ${length}.` : undefined
}

/** A picture's image at a size, from the server (which draws it from the SVG and caches it). */
export const pictureUrl = (id: number, size: number) => api.url(`/api/pictures/${id}/png?size=${size}`)
