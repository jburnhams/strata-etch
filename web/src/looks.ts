// What the Looks page and the model page share about the server's looks: their types, keys and picture addresses.
import type { Schema } from './api.generated'
import { api } from './api'

export type Look = Schema<'LookInfo'>
export type Collection = Schema<'Collection'>
export type Render = Schema<'Render'>

export const lookKeys = {
  looks: ['looks'],
  scenes: ['looks', 'scenes'],
  drawn: (src: string) => ['looks', 'drawn', src],
  render: (id: number, look: string, size: number) => ['looks', 'render', id, look, size],
} as const

/** A model in one of the server's looks, on the look's own ground. */
export const lookStillUrl = (id: number, look: string) => api.url(`/api/models/${id}/still.png?look=${look}&ground=true`)
export const sceneStillUrl = (scene: string, look: string, size: number) =>
  api.url(`/api/v1/scenes/${scene}/still.png?look=${look}&size=${size}`)
export const renderUrl = (id: number, look: string, size: number) => api.url(`/api/models/${id}/render.png?look=${look}&size=${size}`)

export const renderSizes = [1024, 2048, 4096] as const

/** Where `LookViewer` reads from: the looks' own files, and the arrays of what is drawn. */
export const lookFilesUrl = () => api.url('/api/v1/looks/files/')
export const modelSceneUrl = (id: number, part: 'json' | 'bin') => api.url(`/api/v1/models/${id}/scene.${part}`)
export const namedSceneUrl = (scene: string, part: 'json' | 'bin') => api.url(`/api/v1/scenes/${scene}/scene.${part}`)
