// The library as a tree: the categories under where you are as tiles, and below them the pictures that are in none
// of them. A category with fewer pictures than the chosen size gets no tile, and its pictures show here instead.
// Where you are is in the URL (?node=mammals&fold=24), so a link opens the same place.
import { AssetLibrary, EmptyState, format, PageHeader, useLoad } from 'strata-react'
import { Link, useSearchParams } from 'react-router'
import { api, keys, pictureUrl, type PictureSummary, statusWord } from '../api'
import { PAGE_SIZE } from './LibraryScreen'

export const FOLDS = [12, 24, 48, 96]
const FOLD = 24

export function BrowseScreen() {
  const [params] = useSearchParams()
  const node = params.get('node') ?? ''
  const asked = Number(params.get('fold'))
  const fold = FOLDS.includes(asked) ? asked : FOLD
  const view = useLoad({
    queryKey: [...keys.pictures, 'browse', node, fold],
    queryFn: () => api.get('/api/browse', { query: { node, fold } }),
  })
  const to = (key: string) => `/browse?${new URLSearchParams({ node: key, fold: String(fold) }).toString()}`
  const data = view.status === 'ready' ? view.data : undefined
  const here = data?.trail.at(-1)?.label ?? 'Everything'

  return (
    <>
      <PageHeader title="Browse" scope={here} finding={data ? { text: `${format.count(data.total, 'picture')} here.` } : undefined} />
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
                        <img key={id} src={pictureUrl(id, 64)} alt="" width={40} height={40} loading="lazy" />
                      ))}
                    </span>
                    <span>{b.label}</span>
                    <span className="text-sm">{format.count(b.pictures, 'picture')}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      {/* Outside the check above: the grid and the box being typed in stay while the categories are read again. */}
      <AssetLibrary<PictureSummary>
        label="Pictures"
        moreLabel="Show more pictures"
        end="That is every picture here."
        fields={[
          {
            param: 'fold',
            label: 'Smallest category shown',
            any: `${FOLD} pictures`,
            options: FOLDS.filter(f => f !== FOLD).map(f => ({ value: String(f), label: `${f} pictures` })),
          },
        ]}
        search={{ param: 'q', label: 'Search here', placeholder: 'a name, a word it goes with' }}
        queryKey={[...keys.pictures, 'browse', node, fold]}
        load={({ chosen, cursor, signal }) =>
          api.get('/api/pictures', {
            // A search looks through everything under here, folded or not.
            query: {
              node,
              fold: chosen.q ? 0 : fold,
              q: chosen.q ?? '',
              after: cursor === undefined ? null : Number(cursor),
              limit: PAGE_SIZE,
            },
            signal,
          })
        }
        itemKey={p => String(p.id)}
        tile={p => ({
          to: `/pictures/${p.id}`,
          image: pictureUrl(p.id, 128),
          name: p.name,
          detail: statusWord(p.status),
          attention: p.status !== 'approved',
        })}
        empty={
          <EmptyState title="No pictures to show">
            A search looks through everything here. Without one, pictures in the categories above are inside them.
          </EmptyState>
        }
      />
    </>
  )
}
