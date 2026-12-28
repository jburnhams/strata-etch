import { describe, expect, it } from 'vite-plus/test'
import {
  backendWords,
  describeMaterial,
  describeMaterialLibrary,
  materialGlbUrl,
  materialStatusWords,
  materialSwatchUrl,
  materialUsagePath,
} from '../../src/materials'

describe('materials helpers', () => {
  it('describes library counts cleanly across empty, rejected-only, singular, plural, and waiting states', () => {
    expect(
      describeMaterialLibrary({ materials: 0, textured: 0, waiting: 0, families: {}, families_by_status: {}, statuses: {} }),
    ).toContain('etch materials load')
    expect(
      describeMaterialLibrary({
        materials: 0,
        textured: 0,
        waiting: 0,
        families: {},
        families_by_status: { rejected: { metal: 1 } },
        statuses: { approved: 0, candidate: 0, rejected: 1 },
      }),
    ).toBe('0 approved across 0 families (0 textured).')
    expect(
      describeMaterialLibrary({ materials: 1, textured: 1, waiting: 0, families: { wood: 1 }, families_by_status: {}, statuses: {} }),
    ).toBe('1 approved across 1 family (1 textured).')
    expect(
      describeMaterialLibrary({
        materials: 3,
        textured: 2,
        waiting: 4,
        families: { stone: 2, wood: 1 },
        families_by_status: {},
        statuses: {},
      }),
    ).toBe('3 approved across 2 families (2 textured); 4 waiting for review.')
  })

  it('describes status, backend labels, URLs, and usage paths', () => {
    expect(describeMaterial({ name: 'brick material', status: 'approved', textured: true })).toBe(
      'Apps may ask for “brick” with or without a baked surface texture.',
    )
    expect(describeMaterial({ name: 'steel', status: 'approved', textured: false })).toBe('Apps may ask for “steel” as plain PBR factors.')
    expect(describeMaterial({ name: 'asphalt', status: 'candidate', textured: true })).toContain('No one has decided')
    expect(describeMaterial({ name: 'plain metal', status: 'rejected', textured: false })).toContain('rejected')
    expect(materialUsagePath({ name: 'brick material', variant: '', textured: true })).toBe(
      '/api/v1/models/<name>/model.glb?material=brick&texture=512',
    )
    expect(materialUsagePath({ name: 'steel', variant: '', textured: false })).toBe('/api/v1/models/<name>/model.glb?material=steel')
    expect(materialSwatchUrl(7)).toContain('/api/materials/7/swatch.png')
    expect(materialGlbUrl(7)).toContain('/api/materials/7/swatch.glb')
    expect(materialStatusWords.candidate).toBe('Waiting for a decision')
    expect(backendWords.procedural).toBe('Procedural PBR')
  })
})
