// The Looks endpoints as msw answers them: two collections, two scenes, and renders that finish when asked again.
import { http, HttpResponse } from 'msw'
import type { Schema } from '../api.generated'

const look = (name: string, title: string, collection: string, more: Partial<Schema<'LookInfo'>> = {}): Schema<'LookInfo'> => ({
  name,
  still: name,
  title,
  about: `What ${title.toLowerCase()} does to a model.`,
  collection,
  ground: [0.1, 0.07, 0.05],
  version: 1,
  numbers: {},
  credit: null,
  ...more,
})

export const lookList: Schema<'Looks'> = {
  files: '/api/v1/looks/bundle/0.json',
  collections: [
    { name: 'Ours', looks: [look('lamplit', 'Lamplit', 'Ours', { numbers: { grain: 0.5, lamp: [1, 0.72, 0.42] } })] },
    {
      name: 'Print and pen',
      looks: [
        look('pencil', 'Pencil', 'Print and pen', { credit: { by: 'Ada Example', licence: 'MIT', source: 'https://example.org/pencil' } }),
      ],
    },
  ],
}

// 1x1 PNG
const PIXEL = Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkqK+vBwADhgGAWjR9awAAAABJRU5ErkJggg=='), c =>
  c.charCodeAt(0),
)
const png = () => new HttpResponse(PIXEL, { headers: { 'Content-Type': 'image/png' } })

const at = (path: string) => `*${path}`
const renders = new Map<string, Schema<'Render'>>()
export const resetLookMock = () => renders.clear()

const viewed = (base: string): Schema<'Viewed'> => ({
  scene: `${base}/scene.json`,
  data: `${base}/scene.bin`,
  light_scene: `${base}/scene.json?detail=light`,
  light_data: `${base}/scene.bin?detail=light`,
})

const renderKey = (url: string) => {
  const u = new URL(url)
  return { key: u.pathname + u.search, size: Number(u.searchParams.get('size')) }
}

export const lookHandlers = [
  http.get(at('/api/v1/looks'), () => HttpResponse.json(lookList)),
  http.get(at('/api/v1/scenes'), () =>
    HttpResponse.json({
      scenes: [
        { name: 'shop', title: 'The potion shop', missing: [], viewed: viewed('/api/v1/scenes/shop') },
        { name: 'yard', title: 'The yard', missing: ['bicycle'], viewed: viewed('/api/v1/scenes/yard') },
      ],
    } satisfies Schema<'Scenes'>),
  ),
  http.get(at('/api/v1/models/:id/viewed'), ({ params }) => HttpResponse.json(viewed(`/api/v1/models/${String(params.id)}`))),
  http.get(at('/api/v1/scenes/:name/still.png'), png),
  http.get(at('/api/models/:id/render'), ({ request }) => {
    const { key, size } = renderKey(request.url)
    const held = renders.get(key)
    if (held?.state === 'queued') renders.set(key, { ...held, state: 'done' })
    return HttpResponse.json(held ?? { state: 'none', size, reason: '', smaller: null })
  }),
  http.post(at('/api/models/:id/render'), ({ request }) => {
    const { key, size } = renderKey(request.url)
    const made: Schema<'Render'> = { state: 'queued', size, reason: '', smaller: null }
    renders.set(key, made)
    return HttpResponse.json(made)
  }),
  http.get(at('/api/models/:id/render.png'), png),
]

/** A card without the room for the largest size. */
export const renderTooBig = http.get(at('/api/models/:id/render'), ({ request }) => {
  const { size } = renderKey(request.url)
  return HttpResponse.json({
    state: 'failed',
    size,
    reason: `The graphics card did not have room for ${size} pixels just now; try a smaller size.`,
    smaller: size / 2,
  } satisfies Schema<'Render'>)
})
