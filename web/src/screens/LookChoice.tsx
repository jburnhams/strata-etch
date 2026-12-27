// Which look a model is shown in: the four that have a picture of their own, or one of the server's collections. Kept in
// the address (`?look=`), so it stays from one model to the next and a link opens it.
import { Field, NativeSelect, ToggleGroup, useLoad, useSearchParam } from 'strata-react'
import { looksLoad, lookStillUrl } from '../looks'
import { type Look, looks, stillUrl } from '../models'

export function useLookChoice(id: number) {
  const [chosen, setLook] = useSearchParam<string>('look', { default: 'standard', parse: raw => /^[a-z0-9-]+$/.test(raw) })
  const served = useLoad(looksLoad)
  const collections = served.status === 'ready' ? served.data.collections : []
  // With it, where the one file of them all is.
  const drawn = (served.status === 'ready' ? [served.data] : [])
    .flatMap(d => d.collections.flatMap(c => c.looks.map(l => ({ ...l, files: d.files }))))
    .find(l => l.still === chosen)
  const plain: Look = looks.find(l => l.value === chosen)?.value ?? 'standard'
  return {
    collections,
    drawn,
    plain,
    setLook,
    /** What the viewer is told: the look's name, and the server's picture for a browser with no WebGPU. A realistic
     * picture takes a while to draw the first time, so the standard one stands in for it. */
    viewer: drawn
      ? { look: drawn.name, still: lookStillUrl(id, drawn.still) }
      : { look: plain, still: stillUrl(id, plain === 'realistic' ? 'standard' : plain) },
  }
}

export function LookChoice({ choice }: { choice: ReturnType<typeof useLookChoice> }) {
  return (
    <>
      <ToggleGroup label="Look" param="look" options={looks} className="justify-self-start" />
      <Field label="Or draw it as">
        <NativeSelect value={choice.drawn?.still ?? ''} onChange={e => choice.setLook(e.target.value || 'standard')}>
          <option value="">None of these</option>
          {choice.collections.map(c => (
            <optgroup key={c.name} label={c.name}>
              {c.looks.map(l => (
                <option key={l.still} value={l.still}>
                  {l.title}
                </option>
              ))}
            </optgroup>
          ))}
        </NativeSelect>
      </Field>
    </>
  )
}
