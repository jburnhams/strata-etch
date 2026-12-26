// A picture the server draws when first asked for: until then it answers 202, so it is asked for again until it is there.
import { DataView, EmptyState, Skeleton, useLoad } from 'strata-react'
import { lookKeys } from '../looks'

async function isDrawn(src: string): Promise<boolean> {
  const answer = await fetch(src)
  if (answer.status === 202) return false
  if (answer.ok) return true
  const said = (await answer.json().catch(() => ({}))) as { detail?: string }
  throw new Error(said.detail ?? `The picture could not be had (${answer.status}).`)
}

function Waiting() {
  return (
    <div className="grid gap-1">
      <Skeleton className="aspect-square w-full" />
      <p className="type-body-sm text-muted-foreground">Drawing…</p>
    </div>
  )
}

export function DrawnPicture({ src, alt }: { src: string; alt: string }) {
  const load = useLoad({
    queryKey: lookKeys.drawn(src),
    queryFn: () => isDrawn(src),
    refetchInterval: query => (query.state.data === false ? 1500 : false),
  })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<Waiting />}
      empty={<EmptyState title="No picture">Nothing was drawn.</EmptyState>}
    >
      {done => (done ? <img src={src} alt={alt} className="aspect-square w-full rounded-control" /> : <Waiting />)}
    </DataView>
  )
}
