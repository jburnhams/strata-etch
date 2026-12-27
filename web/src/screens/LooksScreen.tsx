// The one question: "What would our models look like drawn this way?" A scene to try the looks on, one look large with
// what it is and whose work, and every look as a small picture of the same scene, in its collections.
// The browser draws them all (strata-react): the large one to turn round, the small ones turning with it. Where it
// has no WebGPU they are the server's pictures.
import { useState } from 'react'
import { DataView, EmptyState, PageHeader, Skeleton, TextLink, ToggleGroup, useLoad, useSearchParam } from 'strata-react'
import { type LookViewerProps, LookPicture, LookPictures } from 'strata-react/looks'
import { api } from '../api'
import { byName, type Collection, type Look, lookKeys, sceneStillUrl, type Viewed, viewedUrls } from '../looks'
import { DrawnPicture } from './DrawnPicture'
import { LiveLook } from './LiveLook'
import { useGpu } from './gpu'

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
        {data => (
          <DataView state={scenes} isEmpty={() => false} empty={null} skeleton={<Skeleton className="aspect-square w-full max-w-xl" />}>
            {listed => (
              <Gallery
                key={scene}
                collections={data.collections}
                files={api.url(data.files)}
                scene={scene}
                viewed={listed.scenes.find(s => s.name === scene)?.viewed ?? byName(scene)}
              />
            )}
          </DataView>
        )}
      </DataView>
    </div>
  )
}

type GalleryProps = { collections: Collection[]; files: string; scene: string; viewed: Viewed }

function Gallery({ collections, files, scene, viewed }: GalleryProps) {
  // The small pictures take the light copy: at their size it looks the same and arrives far sooner.
  const at = viewedUrls(viewed)
  const all = collections.flatMap(c => c.looks)
  const [asked] = useSearchParam<string>('look', { default: 'lamplit', parse: raw => all.some(l => l.still === raw) })
  const chosen = all.find(l => l.still === asked) ?? all[0]!
  const gpu = useGpu()
  // Where the large one is seen from, so the small ones turn with it.
  const [view, setView] = useState<LookViewerProps['view']>()
  return (
    <LookPictures looks={files} scene={at.light.scene} data={at.light.data} view={view}>
      <div className="grid gap-8">
        <div className="grid items-start gap-8 md:grid-cols-2">
          <LiveLook
            label={chosen.title}
            look={chosen.name}
            looks={files}
            scene={at.scene}
            data={at.data}
            quick={at.light}
            still={sceneStillUrl(scene, chosen.still, 1024)}
            view={view}
            onViewChange={setView}
          />
          <About look={chosen} />
        </div>
        {collections.map(c => (
          <section key={c.name} aria-label={c.name} className="grid gap-3">
            <h2 className="type-heading">{c.name}</h2>
            <ul className="grid grid-cols-2 gap-4 sm:grid-cols-4">
              {c.looks.map(l => (
                <li key={l.name} className="grid content-start gap-1">
                  {gpu === false ? (
                    <DrawnPicture src={sceneStillUrl(scene, l.still, 256)} alt="" />
                  ) : (
                    <LookPicture look={l.name} label="" />
                  )}
                  <TextLink to={`/looks?scene=${scene}&look=${l.still}`} aria-current={l === chosen ? 'true' : undefined}>
                    {l.title}
                  </TextLink>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
    </LookPictures>
  )
}

function About({ look }: { look: Look }) {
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
    </section>
  )
}
