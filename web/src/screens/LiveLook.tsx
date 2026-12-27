// A model or scene in one of the server's looks, drawn live in the browser to turn round. The server's picture of the
// same look stands in until then, and stays where the browser has no WebGPU.
import { LookViewer } from 'strata-react/looks'
import { lookFilesUrl } from '../looks'
import { useDrawn } from './DrawnPicture'

export function LiveLook(props: { label: string; look: string; scene: string; data: string; still: string }) {
  const drawn = useDrawn(props.still)
  // Not before the server has drawn it: until then the address answers with no picture.
  const still = drawn.status === 'ready' && drawn.data ? props.still : undefined
  return <LookViewer {...props} still={still} looks={lookFilesUrl()} />
}
