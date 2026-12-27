// A model or scene in one of the server's looks, drawn live in the browser to turn round. Where the browser has no
// WebGPU, the server's picture of the same look stands in its place.
import { type LookViewerProps, LookViewer } from 'strata-react/looks'
import { lookFilesUrl } from '../looks'
import { useDrawn } from './DrawnPicture'
import { useGpu } from './gpu'

type Props = Omit<LookViewerProps, 'looks' | 'still'> & { still: string }

export function LiveLook({ still, ...props }: Props) {
  const gpu = useGpu()
  return gpu === false ? <Stilled {...props} still={still} /> : <LookViewer {...props} looks={lookFilesUrl()} />
}

function Stilled({ still, ...props }: Props) {
  const drawn = useDrawn(still)
  // Not before the server has drawn it: until then the address answers with no picture.
  const ready = drawn.status === 'ready' && drawn.data ? still : undefined
  return <LookViewer {...props} still={ready} looks={lookFilesUrl()} />
}
