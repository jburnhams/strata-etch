// The library as a tree: the categories under where you are as tiles, and below them what is in none of them, for the
// 2D pictures, the 3D models, the materials or the sounds. A category with fewer than the chosen size gets no tile, and its assets show here
// instead. Where you are is in the URL (?show=models&node=mammals&fold=24), so a link opens the same place.
import {
  apiPage,
  AssetLibrary,
  EmptyState,
  Field,
  format,
  InfiniteList,
  Input,
  NativeSelect,
  PageHeader,
  Skeleton,
  useInfiniteLoad,
  useLoad,
  useSearchParam,
} from 'strata-react'
import { Link, useSearchParams } from 'react-router'
import { api, keys, pictureUrl, type PictureSummary, statusWord } from '../api'
import { type MaterialOffer, materialKeys, materialSwatchUrl } from '../materials'
import { type ModelSummary, stillUrl } from '../models'
import { soundKeys, type SoundSummary } from '../sounds'
import { SoundRow } from './SoundsScreen'
import { PAGE_SIZE } from './LibraryScreen'

export const FOLDS = [12, 24, 48, 96]
const FOLD = 24

const kinds = {
  pictures: { tab: '2D pictures', one: 'picture', label: 'Pictures', image: (id: number) => pictureUrl(id, 64) },
  models: { tab: '3D models', one: 'model', label: 'Models', image: stillUrl },
  materials: { tab: 'Materials', one: 'material', label: 'Materials', image: materialSwatchUrl },
  sounds: { tab: 'Sounds', one: 'sound', label: 'Sounds', image: stillUrl }, // never drawn: a sound has no preview
}
type Kind = keyof typeof kinds

export function BrowseScreen() {
  const [params] = useSearchParams()
  const node = params.get('node') ?? ''
  const asked = Number(params.get('fold'))
  const fold = FOLDS.includes(asked) ? asked : FOLD
  const show = params.get('show') ?? ''
  const kind: Kind = Object.hasOwn(kinds, show) ? (show as Kind) : 'pictures'
  const { one, label, image } = kinds[kind]
  const view = useLoad({
    // Under the kind's own key, so approving one reads these counts again with its lists.
    queryKey: [kinds[kind].label.toLowerCase(), 'browse-tree', node, fold],
    queryFn: () => api.get('/api/browse', { query: { kind, node, fold } }),
  })
  const to = (key: string, show: Kind = kind) =>
    `/browse?${new URLSearchParams({ ...(show !== 'pictures' && { show }), node: key, fold: String(fold) }).toString()}`
  // Materials have a tree of their own (families), so a place in one tree means nothing in the other.
  const across = (show: Kind) => to((show === 'materials') === (kind === 'materials') ? node : '', show)
  const data = view.status === 'ready' ? view.data : undefined
  const here = data?.trail.at(-1)?.label ?? 'Everything'

  const fields = [
    {
      param: 'fold',
      label: 'Smallest category shown',
      any: `${FOLD}`,
      options: FOLDS.filter(f => f !== FOLD).map(f => ({ value: String(f), label: `${f}` })),
    },
  ]
  const search = { param: 'q', label: 'Search here', placeholder: 'a name, a word it goes with' }
  const empty = (
    <EmptyState title={`No ${label.toLowerCase()} to show`}>
      A search looks through everything here. Without one, what is in the categories above is inside them.
    </EmptyState>
  )
  // A search looks through everything under here, folded or not.
  const query = (chosen: Record<string, string>, cursor: string | undefined) => ({
    node,
    fold: chosen.q ? 0 : fold,
    q: chosen.q ?? '',
    after: cursor === undefined ? null : Number(cursor),
    limit: PAGE_SIZE,
  })

  return (
    <>
      <PageHeader title="Browse" scope={here} finding={data ? { text: `${format.count(data.total, one)} here.` } : undefined} />
      <nav aria-label="What to browse" className="flex gap-4">
        {(Object.keys(kinds) as Kind[]).map(k => (
          <Link
            key={k}
            to={across(k)}
            aria-current={k === kind ? 'page' : undefined}
            className={k === kind ? 'font-semibold underline' : ''}
          >
            {kinds[k].tab}
          </Link>
        ))}
      </nav>
      {view.status === 'error' && <EmptyState title="The categories could not be read">{view.message}</EmptyState>}
      {data && (
        <>
          <nav aria-label="Where you are" className="flex flex-wrap gap-2">
            <Link to={to('')} className="underline">
              Everything
            </Link>
            {data.trail.map(c => (
              <span key={c.key}>
                /{' '}
                <Link to={to(c.key)} className="underline">
                  {c.label}
                </Link>
              </span>
            ))}
          </nav>
          {data.branches.length > 0 && (
            <ul aria-label="Categories" className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {data.branches.map(b => (
                <li key={b.key}>
                  <Link to={to(b.key)} className="grid gap-2 rounded-lg border p-3">
                    <span className="flex gap-1" aria-hidden="true">
                      {b.previews.map(id => (
                        <img key={id} src={image(id)} alt="" width={40} height={40} loading="lazy" />
                      ))}
                    </span>
                    <span>{b.label}</span>
                    <span className="text-sm">{format.count(b.count, one)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {/* Outside the check above: the grid and the box being typed in stay while the categories are read again. */}
      {kind === 'pictures' ? (
        <AssetLibrary<PictureSummary>
          label={label}
          moreLabel="Show more pictures"
          end="That is every picture here."
          fields={fields}
          search={search}
          queryKey={[...keys.pictures, 'browse', node, fold]}
          load={({ chosen, cursor, signal }) => api.get('/api/pictures', { query: query(chosen, cursor), signal })}
          itemKey={p => String(p.id)}
          tile={p => ({
            to: `/pictures/${p.id}`,
            image: pictureUrl(p.id, 128),
            name: p.name,
            detail: statusWord(p.status),
            attention: p.status !== 'approved',
          })}
          empty={empty}
        />
      ) : kind === 'models' ? (
        <AssetLibrary<ModelSummary>
          label={label}
          moreLabel="Show more models"
          end="That is every model here."
          fields={fields}
          search={search}
          queryKey={['models', 'browse', node, fold]}
          load={({ chosen, cursor, signal }) => api.get('/api/models', { query: query(chosen, cursor), signal })}
          itemKey={m => String(m.id)}
          tile={m => ({ to: `/models/${m.id}`, image: stillUrl(m.id), name: m.name, detail: m.variant || m.category })}
          tileSize="lg"
          empty={empty}
        />
      ) : kind === 'materials' ? (
        <AssetLibrary<MaterialOffer>
          label={label}
          moreLabel="Show more materials"
          end="That is every material here."
          fields={fields}
          search={search}
          queryKey={[...materialKeys.materials, 'browse', node, fold]}
          load={({ chosen, cursor, signal }) => api.get('/api/materials', { query: query(chosen, cursor), signal })}
          itemKey={m => String(m.id)}
          tile={m => ({ to: `/materials/${m.id}`, image: materialSwatchUrl(m.id), name: m.variant || m.name, detail: m.family })}
          tileSize="lg"
          empty={empty}
        />
      ) : (
        <SoundsHere node={node} fold={fold} query={(chosen, cursor) => ({ ...query(chosen, cursor), status: 'approved' })} empty={empty} />
      )}
    </>
  )
}

/** The sounds shown here. A sound has no picture for a tile, so this is the Sounds screen's list of rows, with the same
 *  search and size choice as the other kinds. */
function SoundsHere({
  node,
  fold,
  query,
  empty,
}: {
  node: string
  fold: number
  query: (
    chosen: Record<string, string>,
    cursor: string | undefined,
  ) => { node: string; fold: number; q: string; after: number | null; limit: number; status: string }
  empty: React.ReactElement
}) {
  const [q, setQ] = useSearchParam<string>('q', { default: '' })
  const [, setFold] = useSearchParam<string>('fold', { default: String(FOLD) })
  const list = useInfiniteLoad({
    queryKey: [...soundKeys.sounds, 'browse', node, fold, q],
    queryFn: ({ cursor, signal }) => api.get('/api/sounds', { query: query({ q }, cursor), signal }),
    itemKey: (s: SoundSummary) => String(s.id),
    ...apiPage<SoundSummary>(),
  })
  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Search here">
          <Input type="search" value={q} placeholder="cat, meow" onChange={e => setQ(e.target.value)} autoComplete="off" />
        </Field>
        <Field label="Smallest category shown">
          <NativeSelect value={String(fold)} onChange={e => setFold(e.target.value)}>
            {FOLDS.map(f => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </NativeSelect>
        </Field>
      </div>
      <InfiniteList
        state={list}
        label="Sounds"
        moreLabel="Show more sounds"
        scroll="page"
        listClassName="grid gap-0 divide-y divide-border"
        skeleton={<Skeleton className="h-8" />}
        moreSkeleton={<Skeleton className="h-8" />}
        empty={empty}
        end="That is every sound here."
      >
        {s => <SoundRow s={s} />}
      </InfiniteList>
    </>
  )
}
