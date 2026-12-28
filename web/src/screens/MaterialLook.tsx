// A material's 1-metre bevelled sample block drawn live with WebGPU in one of the server's looks, falling back to its
// cached textured PNG swatch when the browser has no WebGPU.
import type { LookViewerProps } from 'strata-react/looks'
import { lazy, Suspense } from 'react'
import { Skeleton, useLoad } from 'strata-react'
import { api } from '../api'
import { looksLoad, viewedUrls } from '../looks'
import { materialSwatchUrl, materialViewedLoad } from '../materials'

const LiveLook = lazy(() => import('./LiveLook').then(m => ({ default: m.LiveLook })))

type Props = Pick<LookViewerProps, 'label'> & {
  id: number
  look: string
}

const waiting = <Skeleton className="aspect-square w-full" />

export function MaterialLook({ id, look, label }: Props) {
  const served = useLoad(looksLoad)
  const viewed = useLoad(materialViewedLoad(id))
  const still = materialSwatchUrl(id)
  if (served.status === 'error' || viewed.status === 'error') {
    return <img src={still} alt={label} className="aspect-square w-full rounded-surface border border-border bg-muted object-contain" />
  }
  if (served.status === 'loading' || viewed.status === 'loading') return waiting
  const urls = viewedUrls(viewed.data)
  return (
    <Suspense fallback={waiting}>
      <LiveLook
        label={label}
        look={look}
        still={still}
        looks={api.url(served.data.files)}
        scene={urls.scene}
        data={urls.data}
        quick={urls.light}
      />
    </Suspense>
  )
}
