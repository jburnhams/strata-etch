// The one question: "Is this the model we want, and may an app be given it?" The model itself, to turn round; what
// was decided and the buttons that change it; then what an app asks for to get it, and where it came from.
// The viewer brings three.js, most of a megabyte that no other screen needs, so it is loaded with this page.
// A model whose file has a body with a mass can be played with under Physics: dragged, thrown, its joints worked, and
// ridden if it is a vehicle. That is strata-react's player, on Babylon.js and Havok, loaded only when somebody asks.
import havokUrl from '@babylonjs/havok/lib/esm/HavokPhysics.wasm?url'
import { useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { useParams, useSearchParams } from 'react-router'
import {
  Button,
  ButtonLink,
  DataView,
  EmptyState,
  Field,
  format,
  NativeSelect,
  PageHeader,
  PropertyList,
  ReviewActions,
  Skeleton,
  TextLink,
  ToggleGroup,
  useLoad,
  useSearchParam,
} from 'strata-react'
import {
  type Action,
  type Choices,
  chosenQuery,
  colourParam,
  fullName,
  exportUrl,
  glbUrl,
  keys,
  type Level,
  levels,
  type Look,
  materialParam,
  soundUrl,
  looks,
  type ModelDetail,
  namedPath,
  statusWords,
  stillUrl,
} from '../models'
import { api } from '../api'
import { lookKeys } from '../looks'
import { DrawnLook } from './DrawnLook'

const ModelViewer = lazy(() => import('strata-react/model').then(m => ({ default: m.ModelViewer })))
const ScenePlayer = lazy(() => import('strata-react/interactive').then(m => ({ default: m.ScenePlayer })))

const views = [
  { value: 'look', label: 'Look' },
  { value: 'physics', label: 'Physics' },
]

/** Whether an app that asks for this name is given this model, and if not, why. */
export function describeModel(m: ModelDetail): string {
  if (m.status === 'candidate') return 'No one has decided on it yet, so no app is given it.'
  if (m.status === 'rejected') return 'It was rejected, so no app is given it.'
  if (m.status === 'superseded') return 'Its pack has a newer version, so this one is kept only for apps that already use it.'
  if (m.answers) return `An app that asks for “${fullName(m)}” is given this one.`
  return `It is approved, but another model is given for “${fullName(m)}”.`
}

/** "65 × 20 × 50 cm" (metres from 3 m up), or nothing when the file's size says nothing about the thing's. */
export function sizeWords(m: Pick<ModelDetail, 'width' | 'height' | 'depth' | 'real_size'>): string | null {
  if (!m.real_size) return null
  const sides = [m.width, m.height, m.depth]
  const [each, unit] = Math.max(...sides) < 3 ? [100, 'cm'] : [1, 'm']
  return `${sides.map(n => format.decimal(n * each)).join(' × ')} ${unit}`
}

export function ModelScreen() {
  const id = Number(useParams().id)
  const load = useLoad({ queryKey: keys.model(id), queryFn: () => api.get('/api/models/{model_id}', { path: { model_id: id } }) })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<ModelSkeleton />}
      empty={<EmptyState title="No such model">The library has no model with that number.</EmptyState>}
    >
      {m => <ModelView key={m.id} m={m} />}
    </DataView>
  )
}

function ModelSkeleton() {
  return (
    <div className="grid gap-8" aria-hidden>
      <Skeleton className="h-16 w-64" />
      <Skeleton className="aspect-square w-full max-w-md" />
    </div>
  )
}

function ModelView({ m }: { m: ModelDetail }) {
  // One of the four the viewer draws itself, or one of the server's looks, which it draws.
  const [chosen_look, setLook] = useSearchParam<string>('look', { default: 'standard', parse: raw => /^[a-z0-9-]+$/.test(raw) })
  const served = useLoad({ queryKey: lookKeys.looks, queryFn: () => api.get('/api/v1/looks') })
  const collections = served.status === 'ready' ? served.data.collections : []
  // With it, where the one file of them all is.
  const drawn = (served.status === 'ready' ? [served.data] : [])
    .flatMap(d => d.collections.flatMap(c => c.looks.map(l => ({ ...l, files: d.files }))))
    .find(l => l.still === chosen_look)
  const look: Look = looks.find(l => l.value === chosen_look)?.value ?? 'standard'
  const isLevel = (raw: string) => levels.some(l => l.value === raw)
  // Two choices: the screen needs far less than a tool that takes the model away.
  const [asked, show] = useSearchParam<Level>('detail', { default: 'medium', parse: isLevel })
  const [wanted] = useSearchParam<Level>('take', { default: 'full', parse: isLevel })
  // A link may ask for a level this model does not have: it is shown as it was made.
  const chosen = m.levels.find(l => l.level === asked)
  const level = chosen?.level ?? 'full'
  const taken = m.levels.find(l => l.level === wanted)?.level ?? 'full'
  const candidates = useLoad({
    queryKey: keys.candidates(m.id),
    queryFn: () => api.get('/api/models/{model_id}/candidates', { path: { model_id: m.id } }),
  })
  const choices = useLoad({
    queryKey: keys.choices(m.id),
    queryFn: () => api.get('/api/models/{model_id}/choices', { path: { model_id: m.id } }),
  })
  const offered = choices.status === 'ready' ? choices.data : undefined
  const [params] = useSearchParams()
  const chosenFile = chosenQuery(params, offered)
  // A sound with no movement to go with is only listed: a viewer never plays it by itself.
  const tied = m.sounds.filter(s => s.clip).map(s => ({ clip: s.clip, at: s.at, src: soundUrl(s.id) }))
  const others = candidates.status === 'ready' ? candidates.data.filter(c => c.id !== m.id).length : 0
  const [view] = useSearchParam<'look' | 'physics'>('view', { default: 'look', parse: raw => views.some(v => v.value === raw) })
  const playing = m.physics && view === 'physics'
  // DataView puts one element between the shell's grid and these, so the gap between them is set again here.
  return (
    <div className="grid gap-8">
      <PageHeader title={fullName(m)} scope={statusWords[m.status]} finding={{ text: describeModel(m) }} />
      <div className="grid items-start gap-8 md:grid-cols-2">
        <Suspense fallback={<Skeleton className="aspect-square w-full" />}>
          <div className="grid min-w-0 gap-3">
            {m.physics && <ToggleGroup label="Show" param="view" options={views} className="justify-self-start" />}
            {playing ? (
              <ScenePlayer
                src={glbUrl(m.id)}
                label={fullName(m)}
                havokUrl={havokUrl}
                physics
                camera={{ yaw: 35, pitch: -18, distance: 4 }}
                aspect={1}
              />
            ) : (
              <>
                <ToggleGroup label="Look" param="look" options={looks} className="justify-self-start" />
                <Field label="Or draw it as">
                  <NativeSelect value={drawn?.still ?? ''} onChange={e => setLook(e.target.value || 'standard')}>
                    <option value="">None of these</option>
                    {collections.map(c => (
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
                {drawn ? (
                  <DrawnLook
                    id={m.id}
                    name={fullName(m)}
                    look={drawn.still}
                    file={drawn.name}
                    title={drawn.title}
                    files={drawn.files}
                    sounds={tied}
                  />
                ) : (
                  <>
                    {m.levels.length > 0 && (
                      // Controlled: with `param` the group takes its first option, Full, as the default.
                      <ToggleGroup
                        label="Detail"
                        value={level}
                        onChange={v => show(v as Level)}
                        options={levels}
                        className="justify-self-start"
                      />
                    )}
                    {/* A realistic picture takes a while to draw the first time, so the standard one stands in for it. */}
                    <ModelViewer
                      src={glbUrl(m.id, level, chosenFile)}
                      sounds={tied}
                      still={stillUrl(m.id, look === 'realistic' ? 'standard' : look)}
                      look={look}
                      label={fullName(m)}
                    />
                    {offered && <Choose choices={offered} chosen={chosenFile} />}
                    <ButtonLink
                      href={stillUrl(m.id, look)}
                      download={`${fullName(m)}, ${look}.png`}
                      variant="outline"
                      className="justify-self-start"
                    >
                      Download this picture
                    </ButtonLink>
                  </>
                )}
              </>
            )}
          </div>
        </Suspense>
        <div className="grid gap-8">
          <Decide m={m} />
          <section aria-labelledby="use" className="grid gap-3">
            <h2 id="use" className="type-heading">
              Use it in an app
            </h2>
            <p className="type-body-sm text-muted-foreground">
              Ask this server for it by name, or by any other name it goes by.
              {m.levels.length > 0 && ' It sends the medium level; add detail=full for all of it.'}
            </p>
            <code className="overflow-x-auto rounded-control bg-muted p-3 type-body-sm">GET {namedPath(m, chosenFile)}</code>
            {m.levels.length > 0 && <ToggleGroup label="Detail to take" param="take" options={levels} className="justify-self-start" />}
            <div className="flex flex-wrap gap-3">
              <ButtonLink href={glbUrl(m.id, taken, chosenFile)} download={`${fullName(m)}.glb`} variant="outline">
                Download the GLB
              </ButtonLink>
              {others > 0 && (
                <ButtonLink to={`/models/compare/${m.id}`} variant="outline">
                  Compare with {format.count(others, 'other')}
                </ButtonLink>
              )}
            </div>
          </section>
          <section aria-labelledby="export" className="grid gap-3">
            <h2 id="export" className="type-heading">
              Export
            </h2>
            <p className="type-body-sm text-muted-foreground">
              A zip to unpack over a Quake 2 game or mod folder, or the still shape for another 3D tool.
            </p>
            <div className="flex flex-wrap gap-3">
              <ButtonLink href={exportUrl(m.id, 'player', taken)} download={`${m.name}-player.zip`} variant="outline">
                Quake 2 player
              </ButtonLink>
              <ButtonLink href={exportUrl(m.id, 'monster', taken)} download={`${m.name}-monster.zip`} variant="outline">
                Quake 2 monster
              </ButtonLink>
              <ButtonLink href={exportUrl(m.id, 'obj', taken)} download={`${m.name}-obj.zip`} variant="outline">
                OBJ
              </ButtonLink>
            </div>
          </section>
          <Sounds m={m} />
          <PropertyList
            label="About this model"
            items={[
              { term: 'Also called', value: m.aliases.join(', ') || null },
              { term: 'Category', value: m.category },
              { term: 'Goes with', value: m.tags.join(', ') || null },
              { term: 'Width, height, depth', value: sizeWords(m) },
              { term: 'Triangles', value: format.integer(chosen?.triangles ?? m.triangles) },
              { term: 'File', value: format.bytes(chosen?.size_bytes ?? m.size_bytes) },
              { term: 'Made by', value: m.author },
              { term: 'Licence', value: m.licence },
              { term: 'Pack', value: m.pack_title },
              { term: 'Source', value: <TextLink href={m.source}>Where it was published</TextLink> },
              { term: 'Added', value: format.dateTime(m.created) },
            ]}
          />
          <Decisions m={m} />
        </div>
      </div>
    </div>
  )
}

/** What the model is shown in: each part (or the whole of a model with none) in a material, and in a colour unless the
 * material's surface brings its own. As made is its own painting. */
function Choose({ choices, chosen }: { choices: Choices; chosen: Record<string, string> }) {
  const [params] = useSearchParams()
  const words = (part: string, what: string) => (part ? `${part.replaceAll('_', ' ')} ${what.toLowerCase()}` : what)
  return (
    <div className="grid gap-3">
      {choices.parts.map(part => {
        const picked = choices.materials.find(m => m.name === params.get(materialParam(part.id)))
        const surface = picked?.textured && choices.bakes
        return (
          <div key={part.id} className="flex flex-wrap items-end gap-3">
            {choices.materials.length > 0 && (
              <Field label={words(part.id, 'Material')}>
                <NativeSelect param={materialParam(part.id)} paramDefault="">
                  <option value="">As made</option>
                  {choices.materials.map(m => (
                    <option key={m.id} value={m.name}>
                      {m.name}
                    </option>
                  ))}
                </NativeSelect>
              </Field>
            )}
            {part.colours.length > 0 && !surface && (
              <Field label={words(part.id, 'Colour')}>
                <NativeSelect param={colourParam(part.id)} paramDefault="">
                  <option value="">{picked ? 'The material’s own' : 'As made'}</option>
                  {part.colours.map(c => (
                    <option key={c.name} value={c.name}>
                      {c.name}
                    </option>
                  ))}
                </NativeSelect>
              </Field>
            )}
          </div>
        )
      })}
      {chosen.texture && <p className="type-caption text-muted-foreground">A surface takes a few seconds the first time.</p>}
    </div>
  )
}

function Decide({ m }: { m: ModelDetail }) {
  const queryClient = useQueryClient()
  const decide = async (action: Action) => {
    const now = await api.post('/api/models/{model_id}/decision', { path: { model_id: m.id }, json: { action, note: '' } })
    queryClient.setQueryData(keys.model(m.id), now)
    // Choosing one model un-chooses another, and every count may move: read the lot again. Not waited for: the decision
    // is kept whether or not the list can be read again.
    void queryClient.invalidateQueries({ queryKey: keys.models })
  }
  // The plain model its name is given anyway has nothing to gain by being chosen for it.
  const given = m.preferred || (m.answers && !m.variant)
  return <ReviewActions label={`Decide about ${fullName(m)}`} status={m.status} preferred={given} onDecide={decide} />
}

/** What the thing sounds like: each plays on its own here, and with its movement in the view. */
function Sounds({ m }: { m: ModelDetail }) {
  if (m.sounds.length === 0) return null
  return (
    <section aria-labelledby="sounds" className="grid gap-3">
      <h2 id="sounds" className="type-heading">
        Sounds
      </h2>
      <ul className="grid gap-2">
        {m.sounds.map(s => (
          <li key={s.id} className="flex flex-wrap items-center gap-3 type-body-sm">
            <Button size="sm" variant="outline" onPress={() => void new Audio(soundUrl(s.id)).play()}>
              Play {s.action}
            </Button>
            <TextLink to={`/sounds/${s.id}`}>Details</TextLink>
            <span className="text-muted-foreground">
              {s.source}, {s.licence}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** What was decided, newest first; an import that brought a newer version decides too. */
function Decisions({ m }: { m: ModelDetail }) {
  if (m.decisions.length === 0) return null
  return (
    <section aria-labelledby="decisions" className="grid gap-3">
      <h2 id="decisions" className="type-heading">
        Decisions
      </h2>
      <ul className="grid gap-2">
        {m.decisions.toReversed().map(d => (
          <li key={d.created} className="type-body-sm">
            {statusWords[d.status]}, {format.dateTime(d.created)}
            {d.note && <span className="block text-muted-foreground">{d.note}</span>}
          </li>
        ))}
      </ul>
    </section>
  )
}
