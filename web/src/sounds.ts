// What the sound screens share: the server's sound types (from api.generated.ts, as models.ts has the models'),
// their query keys, the audio file address, and small formatting helpers tested on their own.
import { format } from 'strata-react'
import { api } from './api'
import type { Schema } from './api.generated'

export type SoundAction = Schema<'SoundAction'>
export type SoundDecisionOut = Schema<'SoundDecisionOut'>
export type SoundDetail = Schema<'SoundDetail'>
export type SoundFacets = Schema<'SoundFacets'>
export type SoundIn = Schema<'SoundIn'>
export type SoundPage = Schema<'Page_SoundSummary_'>
export type SoundRequestIn = Schema<'SoundRequestIn'>
export type SoundRequestOut = Schema<'SoundRequestOut'>
export type SoundRequestPage = Schema<'Page_SoundRequestOut_'>
export type SoundSummary = Schema<'SoundSummary'>
export type SoundStatus = SoundSummary['status']

/** The query keys the sound screens share, so a write can invalidate every read it changes. */
export const soundKeys = {
  sounds: ['sounds'],
  facets: ['sounds', 'facets'],
  actions: ['sounds', 'actions'],
  sound: (id: number) => ['sounds', 'one', id],
  requests: ['sounds', 'requests'],
} as const

/** The WAV bytes behind a sound id never change, so the browser may keep them. */
export const soundWavUrl = (id: number) => api.url(`/api/sounds/${id}.wav`)

export const soundStatusWords: Record<SoundStatus, string> = {
  approved: 'Approved',
  candidate: 'Waiting for a decision',
  rejected: 'Rejected',
  superseded: 'Replaced',
}

const familyWords: Record<string, string> = {
  vocalisation: 'Vocalisation',
  locomotion: 'Locomotion',
  impact: 'Impact',
  interaction: 'Interaction',
  mechanism: 'Mechanism',
  music: 'Music',
  nature: 'Nature',
}

/** A taxonomy sound-family value in display form, falling back to the raw word when new. */
export const familyWord = (family: string) => familyWords[family] ?? family

const soundRequestStateWords: Record<SoundRequestOut['state'], string> = {
  answered: 'Answered',
  unapproved: 'A sound exists, not approved yet',
  open: 'No sound yet',
}

export const soundRequestStateWord = (state: SoundRequestOut['state']) => soundRequestStateWords[state]

/** Backend limits from src/etch/sounds.py, checked client-side before sending. */
export const soundLimits = { name: 120, note: 300, clip: 80 } as const

/** Validation message matching the backend's rules, or undefined when the value can be sent. */
export function soundRequestProblem(field: 'name' | 'action' | 'clip' | 'note', value: string): string | undefined {
  const clean = value.trim()
  if (field === 'name' && !clean) return 'Say which thing needs a sound.'
  if (field === 'action' && !clean) return 'Choose a sound action.'
  if (field === 'action') return undefined
  const max = soundLimits[field]
  return clean.length > max ? `Use at most ${max} characters for the ${field}; this is ${clean.length}.` : undefined
}

/** Short duration in seconds using Strata's decimal formatter. */
export const formatDuration = (seconds: number) => `${format.decimal(seconds)}\u00a0s`

/** The Sounds screen's finding: how many sounds exist, across how many actions, and how many wait. */
export function describeSoundLibrary(f: SoundFacets): string {
  const total = f.statuses.reduce((sum, item) => sum + item.count, 0)
  if (total === 0) return 'There are no sounds yet. Add one with “etch sound add” or POST /api/sounds.'
  const waiting = f.statuses.find(s => s.name === 'candidate')?.count ?? 0
  const kept = `${format.count(total, 'sound')} across ${format.count(f.actions.length, 'action')}.`
  return waiting === 0 ? `${kept} All are decided.` : `${kept} ${format.integer(waiting)} still to review.`
}

/** Whether an app asking for this sound's name and action is given this take. */
export function describeSound(s: SoundDetail): string {
  if (s.status === 'candidate') return 'No one has decided on this take yet, so no app is given it.'
  if (s.status === 'rejected') return 'This take was rejected, so no app is given it.'
  if (s.status === 'superseded') return 'Replaced by a newer approved take.'
  if (s.preferred) return `Preferred take for “${s.name}” / “${s.action}”.`
  return `Approved take for “${s.name}” / “${s.action}”.`
}

/** The public `/api/v1/sounds/best.wav` query another app uses to fetch this sound. */
export function v1SoundPath(s: Pick<SoundSummary, 'name' | 'action' | 'asset_id' | 'clip' | 'tags'>): string {
  const params = new URLSearchParams({ name: s.name, action: s.action })
  if (s.asset_id !== null) params.set('asset_id', String(s.asset_id))
  if (s.clip) params.set('clip', s.clip)
  for (const tag of s.tags) params.append('tag', tag)
  return `/api/v1/sounds/best.wav?${params.toString()}`
}

/** Link target for a sound's linked visual asset (picture or 3D model), when one exists. */
export function assetLink(s: Pick<SoundSummary, 'asset_id' | 'asset_kind'>): { to: string; label: string } | null {
  if (s.asset_id === null) return null
  if (s.asset_kind === 'picture') return { to: `/pictures/${s.asset_id}`, label: `Picture #${s.asset_id}` }
  if (s.asset_kind === 'model') return { to: `/models/${s.asset_id}`, label: `Model #${s.asset_id}` }
  return null
}
