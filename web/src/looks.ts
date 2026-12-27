// What the Looks page and the model page share about the server's looks: their types, keys and picture addresses.
import { keepPreviousData } from '@tanstack/react-query'
import type { Schema } from './api.generated'
import { api } from './api'

export type Look = Schema<'LookInfo'>
export type Collection = Schema<'Collection'>
export type Render = Schema<'Render'>
/** Where a viewer reads one scene or model from: medium detail, and a light copy that stands still. */
export type Viewed = Schema<'Viewed'>

export const lookKeys = {
  looks: ['looks'],
  scenes: ['looks', 'scenes'],
  viewed: (id: number, choices: Record<string, string> = {}) => ['looks', 'viewed', id, choices],
  drawn: (src: string) => ['looks', 'drawn', src],
  render: (id: number, look: string, size: number) => ['looks', 'render', id, look, size],
} as const

/** The server's looks, and where the one file of them all is, whose address changes when any of them does. */
export const looksLoad = { queryKey: lookKeys.looks, queryFn: () => api.get('/api/v1/looks') }

/** Where to read a model from, in the materials and colours chosen (`chosenQuery`), if any. */
export const viewedLoad = (id: number, choices: Record<string, string> = {}) => ({
  queryKey: lookKeys.viewed(id, choices),
  // `material.<part>` and `colour.<part>` are read from the query, which the schema cannot name.
  queryFn: () => api.get('/api/v1/models/{model_id}/viewed', { path: { model_id: id }, query: choices }),
  // The model already drawn stays in view while another choice is prepared.
  placeholderData: keepPreviousData,
})

/** A model in one of the server's looks, on the look's own ground. */
export const lookStillUrl = (id: number, look: string) => api.url(`/api/models/${id}/still.png?look=${look}&ground=true`)
export const sceneStillUrl = (scene: string, look: string, size: number) =>
  api.url(`/api/v1/scenes/${scene}/still.png?look=${look}&size=${size}`)
export const renderUrl = (id: number, look: string, size: number) => api.url(`/api/models/${id}/render.png?look=${look}&size=${size}`)

export const renderSizes = [1024, 2048, 4096] as const

/** The server's own addresses, which name what is in a file once it is prepared, so the browser keeps it for good. */
export const viewedUrls = (v: Viewed) => ({
  scene: api.url(v.scene),
  data: api.url(v.data),
  light: { scene: api.url(v.light_scene), data: api.url(v.light_data) },
})
/** A scene the server did not list, asked for by name. */
export const byName = (scene: string): Viewed => ({
  scene: `/api/v1/scenes/${scene}/scene.json`,
  data: `/api/v1/scenes/${scene}/scene.bin`,
  light_scene: `/api/v1/scenes/${scene}/scene.json?detail=light`,
  light_data: `/api/v1/scenes/${scene}/scene.bin?detail=light`,
})
