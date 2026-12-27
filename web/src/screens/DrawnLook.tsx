// A model in one of the server's looks, live, and the bigger render of it a person asks for and keeps.
import { useState } from 'react'
import type { LookViewerProps } from 'strata-react/looks'
import { useQueryClient } from '@tanstack/react-query'
import { Button, ButtonLink, DataView, Field, NativeSelect, Skeleton, useLoad } from 'strata-react'
import { api } from '../api'
import { lookKeys, lookStillUrl, type Render, renderSizes, renderUrl, viewedLoad, viewedUrls } from '../looks'
import { LiveLook } from './LiveLook'

type Props = {
  id: number
  name: string
  /** What `?look=` calls it, and the library's own name, which its files go by. */
  look: string
  file: string
  title: string
  /** Where the one file of every look is. */
  files: string
  /** The model's sounds, each tied to a movement of it. */
  sounds: LookViewerProps['sounds']
  /** The materials and colours to draw it in live (`chosenQuery`). A render is as the model was made. */
  choices: Record<string, string>
}

export function DrawnLook({ id, name, look, file, title, files, sounds, choices }: Props) {
  // The size picked, and the size last asked for: picking another leaves the render already there in view.
  const [size, setSize] = useState<number>(2048)
  const [shown, setShown] = useState<number>(2048)
  const client = useQueryClient()
  const viewed = useLoad(viewedLoad(id, choices))
  const key = lookKeys.render(id, look, shown)
  const asked = { path: { model_id: id }, query: { look, size: shown } }
  const state = useLoad({
    queryKey: key,
    queryFn: () => api.get('/api/models/{model_id}/render', asked),
    refetchInterval: query => (['queued', 'working'].includes(query.state.data?.state ?? '') ? 1500 : false),
  })
  const [refused, setRefused] = useState('')
  const ask = async (wanted: number) => {
    setRefused('')
    setSize(wanted)
    setShown(wanted)
    try {
      const said = await api.post('/api/models/{model_id}/render', { path: asked.path, query: { look, size: wanted } })
      client.setQueryData(lookKeys.render(id, look, wanted), said)
    } catch (error) {
      setRefused(String((error as { reason?: string }).reason))
    }
  }
  const render: Render | undefined = state.status === 'ready' ? state.data : undefined
  const busy = render?.state === 'queued' || render?.state === 'working'
  return (
    <div className="grid gap-3">
      <DataView state={viewed} isEmpty={() => false} empty={null} skeleton={<Skeleton className="aspect-square w-full" />}>
        {found => (
          <LiveLook
            label={`${name}, ${title}`}
            look={file}
            looks={api.url(files)}
            scene={viewedUrls(found).scene}
            data={viewedUrls(found).data}
            quick={viewedUrls(found).light}
            still={lookStillUrl(id, look)}
            sounds={sounds}
          />
        )}
      </DataView>
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Size">
          <NativeSelect value={String(size)} onChange={e => setSize(Number(e.target.value))}>
            {renderSizes.map(s => (
              <option key={s} value={s}>
                {s} pixels
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Button variant="outline" onClick={() => void ask(size)} disabled={busy && size === shown}>
          Render
        </Button>
      </div>
      <p role="status" className="type-body-sm text-muted-foreground">
        {refused ||
          (render?.state === 'queued' && 'Waiting its turn to be drawn…') ||
          (render?.state === 'working' && 'Drawing…') ||
          (render?.state === 'failed' && render.reason) ||
          (render?.state === 'done' && 'Done.')}
      </p>
      {render?.state === 'failed' && render.smaller && (
        <Button variant="outline" className="justify-self-start" onClick={() => void ask(render.smaller!)}>
          Try {render.smaller} pixels
        </Button>
      )}
      {render?.state === 'done' && (
        <>
          <img src={renderUrl(id, look, shown)} alt={`${name}, ${title}, ${shown} pixels`} className="w-full rounded-control" />
          <ButtonLink
            href={renderUrl(id, look, shown)}
            download={`${name}, ${title}, ${shown}.png`}
            variant="outline"
            className="justify-self-start"
          >
            Download the render
          </ButtonLink>
        </>
      )}
    </div>
  )
}
