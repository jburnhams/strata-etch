import { format } from 'strata-react'
import { describe, expect, it } from 'vite-plus/test'
import { initialSounds, soundDetailOf, soundFacetsOf } from '../../src/mocks/sounds/fixtures'
import { soundPage, soundRequestPage } from '../../src/mocks/sounds/handlers'
import {
  assetLink,
  describeSound,
  describeSoundLibrary,
  familyWord,
  formatDuration,
  soundRequestProblem,
  soundRequestStateWord,
  v1SoundPath,
} from '../../src/sounds'

describe('sound helpers', () => {
  it('validates sound request fields against backend limits', () => {
    expect(soundRequestProblem('name', '  ')).toBe('Say which thing needs a sound.')
    expect(soundRequestProblem('name', 'cat')).toBeUndefined()
    expect(soundRequestProblem('name', 'x'.repeat(121))).toBe('Use at most 120 characters for the name; this is 121.')
    expect(soundRequestProblem('action', '')).toBe('Choose a sound action.')
    expect(soundRequestProblem('action', 'meow')).toBeUndefined()
    expect(soundRequestProblem('clip', 'walk')).toBeUndefined()
    expect(soundRequestProblem('clip', 'c'.repeat(81))).toBe('Use at most 80 characters for the clip; this is 81.')
    expect(soundRequestProblem('note', '')).toBeUndefined()
    expect(soundRequestProblem('note', 'n'.repeat(301))).toBe('Use at most 300 characters for the note; this is 301.')
  })

  it('formats families, durations, request states and asset links', () => {
    expect(familyWord('vocalisation')).toBe('Vocalisation')
    expect(familyWord('custom')).toBe('custom')
    expect(soundRequestStateWord('open')).toBe('No sound yet')
    expect(soundRequestStateWord('unapproved')).toBe('A sound exists, not approved yet')
    expect(soundRequestStateWord('answered')).toBe('Answered')
    expect(formatDuration(1.25)).toBe(`${format.decimal(1.25)}\u00a0s`)
    expect(assetLink({ asset_id: null, asset_kind: null })).toBeNull()
    expect(assetLink({ asset_id: 1, asset_kind: 'picture' })).toEqual({ to: '/pictures/1', label: 'Picture #1' })
    expect(assetLink({ asset_id: 3, asset_kind: 'model' })).toEqual({ to: '/models/3', label: 'Model #3' })
    expect(assetLink({ asset_id: 9, asset_kind: 'other' })).toBeNull()
  })

  it('describes the library and individual sound takes', () => {
    expect(describeSoundLibrary(soundFacetsOf([]))).toMatch(/^There are no sounds yet\./)
    expect(describeSoundLibrary(soundFacetsOf(initialSounds))).toBe(
      `${format.count(7, 'sound')} across ${format.count(5, 'action')}. 2 still to review.`,
    )
    expect(describeSoundLibrary(soundFacetsOf(initialSounds.filter(s => s.status !== 'candidate')))).toMatch(/All are decided\.$/)

    const preferred = soundDetailOf(initialSounds[0], initialSounds, {})
    const approved = soundDetailOf(initialSounds[1], initialSounds, {})
    const candidate = soundDetailOf(initialSounds[3], initialSounds, {})
    const rejected = soundDetailOf(initialSounds[5], initialSounds, {})
    const superseded = soundDetailOf(initialSounds[6], initialSounds, {})
    expect(describeSound(preferred)).toBe('Preferred take for “cat” / “meow”.')
    expect(describeSound(approved)).toBe('Approved take for “frog” / “croak”.')
    expect(describeSound(candidate)).toBe('No one has decided on this take yet, so no app is given it.')
    expect(describeSound(rejected)).toBe('This take was rejected, so no app is given it.')
    expect(describeSound(superseded)).toBe('Replaced by a newer approved take.')
  })

  it('builds the public v1 sound lookup path', () => {
    expect(v1SoundPath({ name: 'cat', action: 'meow', asset_id: null, clip: '', tags: [] })).toBe(
      '/api/v1/sounds/best.wav?name=cat&action=meow',
    )
    expect(v1SoundPath({ name: 'tree', action: 'creak', asset_id: 3, clip: 'sway', tags: ['wind', 'soft'] })).toBe(
      '/api/v1/sounds/best.wav?name=tree&action=creak&asset_id=3&clip=sway&tag=wind&tag=soft',
    )
  })

  it('filters and pages mock sounds and requests deterministically', () => {
    expect(soundPage('http://x/api/sounds?q=sway&status=approved', initialSounds).items.map(s => s.id)).toEqual([3])
    expect(soundPage('http://x/api/sounds?limit=2&status=approved', initialSounds)).toMatchObject({ next: '2' })
    expect(
      soundRequestPage('http://x/api/sound-requests?limit=2', [
        {
          id: 3,
          name: 'a',
          action: 'pop',
          asset_id: null,
          clip: '',
          tags: [],
          note: '',
          created: '2026-12-20T00:00:00Z',
          state: 'open',
          sound_id: null,
        },
        {
          id: 2,
          name: 'b',
          action: 'pop',
          asset_id: null,
          clip: '',
          tags: [],
          note: '',
          created: '2026-12-20T00:00:00Z',
          state: 'open',
          sound_id: null,
        },
        {
          id: 1,
          name: 'c',
          action: 'pop',
          asset_id: null,
          clip: '',
          tags: [],
          note: '',
          created: '2026-12-20T00:00:00Z',
          state: 'open',
          sound_id: null,
        },
      ]).next,
    ).toBe('2')
  })
})
