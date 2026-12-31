// The library as a tree: the categories under where you are as tiles, and below them what is in none of them, for the
// 2D pictures or the 3D models. A category with fewer than the chosen size gets no tile, and its assets show here
// instead. Where you are is in the URL (?show=models&node=mammals&fold=24), so a link opens the same place.
import { AssetLibrary, EmptyState, format, PageHeader, useLoad } from 'strata-react'
import { Link, useSearchParams } from 'react-router'
import { api, keys, pictureUrl, type PictureSummary, statusWord } from '../api'
import { type ModelSummary, stillUrl } from '../models'
import { PAGE_SIZE } from './LibraryScreen'

export const FOLDS = [12, 24, 48, 96]
const FOLD = 24

const kinds = {
  pictures: { tab: '2D pictures', one: 'picture', label: 'Pictures', image: (id: number) => pictureUrl(id, 64) },
  models: { tab: '3D models', one: 'model', label: 'Models', image: stillUrl },
}
type Kind = keyof typeof kinds

export function BrowseScreen() {
  const [params] = useSearchParams()
  const node = params.get('node') ?? ''
  const asked = Number(params.get('fold'))
  const fold = FOLDS.includes(asked) ? asked : FOLD
  const kind: Kind = params.get('show') === 'models' ? 'models' : 'pictures'
  const { one, label, image } = kinds[kind]
  const view = useLoad({
    queryKey: ['browse', kind, node, fold],
    queryFn: () => api.get('/api/browse', { query: { kind, node, fold } }),
  })
  const to = (key: string, show: Kind = kind) =>
    `/browse?${new URLSearchParams({ ...(show === 'models' && { show }), node: key, fold: String(fold) }).toString()}`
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
            to={to(node, k)}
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
      ) : (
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
      )}
    </>
  )
}
