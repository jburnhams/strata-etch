// Deterministic sample data for the sounds mock server (handlers.ts).
// Fixed timestamps keep visual regression baselines stable across runs and machines.
import type { SoundAction, SoundDecisionOut, SoundDetail, SoundFacets, SoundRequestOut, SoundSummary } from '../../sounds'

/** Generates a valid tiny silent mono 16-bit PCM WAV buffer so Chromium decodes audio without errors. */
export function makeSilentWav(samples = 800, sampleRate = 8000): Uint8Array {
  const dataBytes = samples * 2
  const buf = new ArrayBuffer(44 + dataBytes)
  const view = new DataView(buf)
  const writeAscii = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i += 1) view.setUint8(offset + i, text.charCodeAt(i))
  }
  writeAscii(0, 'RIFF')
  view.setUint32(4, 36 + dataBytes, true)
  writeAscii(8, 'WAVE')
  writeAscii(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true) // PCM
  view.setUint16(22, 1, true) // mono
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeAscii(36, 'data')
  view.setUint32(40, dataBytes, true)
  return new Uint8Array(buf)
}

export const SILENT_WAV = makeSilentWav()

export const soundActions: SoundAction[] = [
  { id: 'meow', word: 'meow', family: 'vocalisation', aliases: [], audioset_id: 'm/07qrkrw' },
  { id: 'croak', word: 'croak', family: 'vocalisation', aliases: ['ribbit'], audioset_id: 'm/09ld4' },
  { id: 'quack', word: 'quack', family: 'vocalisation', aliases: [], audioset_id: 'm/07qdb04' },
  { id: 'bark', word: 'bark', family: 'vocalisation', aliases: [], audioset_id: 'm/05tny_' },
  { id: 'purr', word: 'purr', family: 'vocalisation', aliases: [], audioset_id: 'm/02yds9' },
  { id: 'creak', word: 'creak', family: 'nature', aliases: [], audioset_id: '' },
  { id: 'bounce', word: 'bounce', family: 'impact', aliases: ['boing'], audioset_id: '' },
  { id: 'pop', word: 'pop', family: 'impact', aliases: [], audioset_id: '' },
]

const baseSummary = {
  asset_id: null,
  asset_kind: null,
  at: 0,
  clip: '',
  duration_s: 0.8,
  origin: 'imported',
  preferred: false,
  sha256: 'b'.repeat(64),
  source: 'Freesound sample pack',
  licence: 'CC0-1.0',
  tags: [] as string[],
}

export const initialSounds: SoundSummary[] = [
  {
    ...baseSummary,
    id: 1,
    concept_id: 1,
    taxonomy_concept_id: 101,
    name: 'cat',
    category: 'animals-nature',
    action: 'meow',
    family: 'vocalisation',
    status: 'approved',
    preferred: true,
    tags: ['soft'],
    url: '/api/v1/sounds/1.wav',
  },
  {
    ...baseSummary,
    id: 2,
    concept_id: 2,
    taxonomy_concept_id: 102,
    name: 'frog',
    category: 'animals-nature',
    action: 'croak',
    family: 'vocalisation',
    status: 'approved',
    asset_id: 1,
    asset_kind: 'picture',
    duration_s: 0.45,
    url: '/api/v1/sounds/2.wav',
  },
  {
    ...baseSummary,
    id: 3,
    concept_id: 3,
    taxonomy_concept_id: 103,
    name: 'tree',
    category: 'animals-nature',
    action: 'creak',
    family: 'nature',
    status: 'approved',
    asset_id: 3,
    asset_kind: 'model',
    clip: 'sway',
    at: 0.25,
    duration_s: 1.2,
    url: '/api/v1/sounds/3.wav',
  },
  {
    ...baseSummary,
    id: 4,
    concept_id: 4,
    taxonomy_concept_id: 104,
    name: 'duck',
    category: 'animals-nature',
    action: 'quack',
    family: 'vocalisation',
    status: 'candidate',
    origin: 'recorded',
    duration_s: 0.55,
    url: '/api/v1/sounds/4.wav',
  },
  {
    ...baseSummary,
    id: 5,
    concept_id: 1,
    taxonomy_concept_id: 101,
    name: 'cat',
    category: 'animals-nature',
    action: 'meow',
    family: 'vocalisation',
    status: 'candidate',
    origin: 'generated',
    duration_s: 0.65,
    url: '/api/v1/sounds/5.wav',
  },
  {
    ...baseSummary,
    id: 6,
    concept_id: 1,
    taxonomy_concept_id: 101,
    name: 'cat',
    category: 'animals-nature',
    action: 'purr',
    family: 'vocalisation',
    status: 'rejected',
    duration_s: 1.5,
    url: '/api/v1/sounds/6.wav',
  },
  {
    ...baseSummary,
    id: 7,
    concept_id: 1,
    taxonomy_concept_id: 101,
    name: 'cat',
    category: 'animals-nature',
    action: 'meow',
    family: 'vocalisation',
    status: 'superseded',
    duration_s: 0.9,
    url: '/api/v1/sounds/7.wav',
  },
]

export const initialSoundDecisions: Record<number, SoundDecisionOut[]> = {
  1: [{ status: 'approved', actor: 'operator', reason: '', note: 'Warm and clear.', created: '2026-12-20T10:30:00Z' }],
  6: [{ status: 'rejected', actor: 'operator', reason: 'unclear', note: 'Too quiet.', created: '2026-12-20T10:45:00Z' }],
  7: [{ status: 'superseded', actor: 'operator', reason: '', note: 'Replaced by take #1.', created: '2026-12-20T10:30:00Z' }],
}

export const initialSoundRequests: SoundRequestOut[] = [
  {
    id: 3,
    name: 'whale',
    action: 'bounce',
    asset_id: null,
    clip: '',
    tags: [],
    note: 'Playful splash bounce',
    created: '2026-12-20T11:30:00Z',
    state: 'open',
    sound_id: null,
  },
  {
    id: 2,
    name: 'duck',
    action: 'quack',
    asset_id: null,
    clip: '',
    tags: ['bright'],
    note: '',
    created: '2026-12-20T11:00:00Z',
    state: 'unapproved',
    sound_id: null,
  },
  {
    id: 1,
    name: 'cat',
    action: 'meow',
    asset_id: null,
    clip: '',
    tags: ['soft'],
    note: 'For the merge game',
    created: '2026-12-20T10:00:00Z',
    state: 'answered',
    sound_id: 1,
  },
]

/** 100 approved sounds for paging tests (three pages of 48). */
export const longSounds: SoundSummary[] = Array.from({ length: 100 }, (_, i) => {
  const sample = soundActions[i % soundActions.length]
  return {
    ...baseSummary,
    id: i + 1,
    concept_id: i + 1,
    taxonomy_concept_id: 200 + i,
    name: `creature ${i + 1}`,
    category: 'animals-nature',
    action: sample.id,
    family: sample.family,
    status: 'approved',
    url: `/api/v1/sounds/${i + 1}.wav`,
  }
})

export function soundFacetsOf(list: SoundSummary[]): SoundFacets {
  const count = (pick: (s: SoundSummary) => string) => {
    const tally = new Map<string, number>()
    for (const s of list) {
      const value = pick(s)
      if (value) tally.set(value, (tally.get(value) ?? 0) + 1)
    }
    return [...tally].sort(([a], [b]) => a.localeCompare(b)).map(([name, n]) => ({ name, count: n }))
  }
  return {
    actions: count(s => s.action),
    categories: count(s => s.category),
    families: count(s => s.family),
    statuses: count(s => s.status),
  }
}

export function soundDetailOf(s: SoundSummary, list: SoundSummary[], decisions: Record<number, SoundDecisionOut[]>): SoundDetail {
  const history = decisions[s.id] ?? []
  return {
    ...s,
    source_ref: `freesound:${s.id}`,
    created: '2026-12-20T09:00:00Z',
    decided: history.at(-1)?.created ?? null,
    decisions: history,
    others: list.filter(other => other.id !== s.id && other.concept_id === s.concept_id && other.action === s.action),
  }
}
