// The one question: "What would our models look like drawn this way?" A scene to try the looks on, one look large with
// what it is and whose work, and every look as a small picture of the same scene, in its collections.
// The pictures are the server's. A live view in the browser (strata-react's LookViewer) takes the large one's place,
// with the look's settings to move, once it is released.
import { DataView, EmptyState, PageHeader, PropertyList, Skeleton, TextLink, ToggleGroup, useLoad, useSearchParam } from 'strata-react'
import { api } from '../api'
import { type Collection, type Look, lookKeys, sceneStillUrl } from '../looks'
import { DrawnPicture } from './DrawnPicture'

export function LooksScreen() {
  const looks = useLoad({ queryKey: lookKeys.looks, queryFn: () => api.get('/api/v1/looks') })
  const scenes = useLoad({ queryKey: lookKeys.scenes, queryFn: () => api.get('/api/v1/scenes') })
  const names = scenes.status === 'ready' ? scenes.data.scenes : []
  const [scene] = useSearchParam<string>('scene', { default: 'shop', parse: raw => /^[a-z]+$/.test(raw) })
  const missing = names.find(s => s.name === scene)?.missing ?? []
  return (
    <div className="grid gap-8">
      <PageHeader title="Looks" finding={{ text: 'Ways of drawing a model, each tried on the same scene.' }} />
      {names.length > 0 && (
        <ToggleGroup
          label="Scene"
          param="scene"
          options={names.map(s => ({ value: s.name, label: s.title }))}
          className="justify-self-start"
        />
      )}
      {missing.length > 0 && (
        <p className="type-body-sm text-muted-foreground">Left out, as this library does not have them: {missing.join(', ')}.</p>
      )}
      <DataView
        state={looks}
        isEmpty={data => data.collections.length === 0}
        skeleton={<Skeleton className="aspect-square w-full max-w-xl" />}
        empty={<EmptyState title="No looks">The server has no looks to show.</EmptyState>}
      >
        {data => <Gallery collections={data.collections} scene={scene} />}
      </DataView>
    </div>
  )
}

function Gallery({ collections, scene }: { collections: Collection[]; scene: string }) {
  const all = collections.flatMap(c => c.looks)
  const [asked] = useSearchParam<string>('look', { default: 'lamplit', parse: raw => all.some(l => l.still === raw) })
  const chosen = all.find(l => l.still === asked) ?? all[0]!
  return (
    <>
      <div className="grid items-start gap-8 md:grid-cols-2">
        <DrawnPicture key={`${scene} ${chosen.still}`} src={sceneStillUrl(scene, chosen.still, 1024)} alt={chosen.title} />
        <About look={chosen} />
      </div>
      {collections.map(c => (
        <section key={c.name} aria-label={c.name} className="grid gap-3">
          <h2 className="type-heading">{c.name}</h2>
          <ul className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            {c.looks.map(l => (
              <li key={l.name} className="grid content-start gap-1">
                <DrawnPicture key={scene} src={sceneStillUrl(scene, l.still, 256)} alt="" />
                <TextLink to={`/looks?scene=${scene}&look=${l.still}`} aria-current={l === chosen ? 'true' : undefined}>
                  {l.title}
                </TextLink>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </>
  )
}

function About({ look }: { look: Look }) {
  const numbers = Object.entries(look.numbers).map(([term, value]) => ({
    term,
    value: Array.isArray(value) ? value.join(', ') : String(value),
  }))
  return (
    <section aria-labelledby="about" className="grid gap-3">
      <h2 id="about" className="type-heading">
        {look.title}
      </h2>
      <p>{look.about}</p>
      <p className="type-body-sm text-muted-foreground">
        {look.credit ? (
          <>
            By {look.credit.by}, {look.credit.licence}. <TextLink href={look.credit.source}>Where it came from</TextLink>.
          </>
        ) : (
          'Our own.'
        )}
      </p>
      {numbers.length > 0 && <PropertyList items={numbers} />}
    </section>
  )
}
