// A model to turn round, drawn with WebGPU in one of the server's looks from the files the server prepared: the light
// copy first, then the medium one.
import type { LookViewerProps } from 'strata-react/looks'
import { lazy, Suspense } from 'react'
import { DataView, Skeleton, useLoad } from 'strata-react'
import { api } from '../api'
import { lookKeys, viewedUrls } from '../looks'
import type { Look } from '../models'

// Its own chunk, with the viewer it needs.
const LiveLook = lazy(() => import('./LiveLook').then(m => ({ default: m.LiveLook })))

type Props = Pick<LookViewerProps, 'label' | 'view' | 'onViewChange' | 'sounds'> & {
  id: number
  look: Look
  /** The server's picture, for a browser with no WebGPU. */
  still: string
}

const waiting = <Skeleton className="aspect-square w-full" />

export function ModelLook({ id, ...props }: Props) {
  // The one file of every look, whose address changes when any of them does.
  const served = useLoad({ queryKey: lookKeys.looks, queryFn: () => api.get('/api/v1/looks') })
  const viewed = useLoad({
    queryKey: lookKeys.viewed(id),
    queryFn: () => api.get('/api/v1/models/{model_id}/viewed', { path: { model_id: id } }),
  })
  return (
    <DataView state={served} isEmpty={() => false} empty={null} skeleton={waiting}>
      {({ files }) => (
        <DataView state={viewed} isEmpty={() => false} empty={null} skeleton={waiting}>
          {found => {
            const urls = viewedUrls(found)
            return (
              <Suspense fallback={waiting}>
                <LiveLook {...props} looks={api.url(files)} scene={urls.scene} data={urls.data} quick={urls.light} />
              </Suspense>
            )
          }}
        </DataView>
      )}
    </DataView>
  )
}
