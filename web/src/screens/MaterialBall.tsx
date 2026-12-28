// A ball of one material with its surface on, to turn round: the grain and the shine are what is being judged, and a
// flat picture of the colour shows neither. A still of the same ball stands in while it loads or cannot be drawn.
import { lazy, Suspense } from 'react'
import { Skeleton } from 'strata-react'
import { api } from '../api'

// Its own chunk, with three.
const ModelViewer = lazy(() => import('strata-react/model').then(m => ({ default: m.ModelViewer })))

/** `src` is the ball's model (`/api/materials/{id}/ball.glb`); its still is beside it. */
export function MaterialBall({ src, label }: { src: string; label: string }) {
  return (
    <Suspense fallback={<Skeleton className="aspect-square w-full" />}>
      <ModelViewer src={api.url(src)} still={api.url(src.replace(/glb$/, 'png'))} label={label} look="realistic" />
    </Suspense>
  )
}
