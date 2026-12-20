// The one question: "Do we have a picture of this, and is it approved?" The finding says how many
// pictures there are and how many wait for approval; then the search and the narrowing (all held in
// the URL, so a link opens the same view: ?q=pet&status=candidate), then the pictures as a grid of
// tiles that opens each one. The library is read a page at a time (useInfiniteLoad over the server's
// cursor, never an offset, so an approval between pages cannot make the next page skip a picture).
import { Link, useSearchParams } from 'react-router'
import {
  apiPage,
  chosenFilters,
  EmptyState,
  FilterBar,
  format,
  InfiniteList,
  PageHeader,
  Skeleton,
  useInfiniteLoad,
  useLoad,
} from 'strata-react'
import { api, type Facets, keys, pictureUrl, type PictureSummary, statusWord } from '../api'

/** Pictures per page: a few screens' worth of tiles, small enough that the first page is quick. */
export const PAGE_SIZE = 48

/** The page's finding: how many pictures, and how many wait for a decision. */
export function describeLibrary(facets: Facets): string {
  if (facets.total === 0) return 'The library is empty. Import the pictures Flashtap uses to start it.'
  const waiting = facets.statuses.find(s => s.name === 'candidate')?.count ?? 0
  const kept = `${format.count(facets.total, 'picture')} in the library.`
  return waiting === 0 ? `${kept} All are approved.` : `${kept} ${format.integer(waiting)} still to approve.`
}

function Tile({ p }: { p: PictureSummary }) {
  return (
    <Link
      to={`/pictures/${p.id}`}
      className="grid justify-items-center gap-2 rounded-surface border border-border p-3 hover:bg-muted"
      aria-label={`${p.name}, ${statusWord(p.status)}`}
    >
      <img src={pictureUrl(p.id, 128)} alt="" width={64} height={64} loading="lazy" className="size-16 object-contain" />
      <span className="type-body-sm truncate">{p.name}</span>
      <span className={p.status === 'approved' ? 'type-caption text-muted-foreground' : 'type-caption text-warning'}>
        {statusWord(p.status)}
      </span>
    </Link>
  )
}

/** Mirrors the grid: the same tile sizes, so nothing moves when the pictures arrive. */
function TilesSkeleton({ count = 12 }: { count?: number }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6" aria-hidden>
      {Array.from({ length: count }, (_, i) => (
        <Skeleton key={i} className="h-32 w-full" />
      ))}
    </div>
  )
}

export function LibraryScreen() {
  const facets = useLoad({ queryKey: keys.facets, queryFn: () => api.get('/api/pictures/facets') })
  const options = (names: { name: string }[] | undefined) => (names ?? []).map(n => ({ value: n.name, label: n.name }))
  const known = facets.status === 'ready' ? facets.data : undefined
  const fields = [
    {
      param: 'status',
      label: 'Status',
      any: 'Any status',
      options: (known?.statuses ?? []).map(s => ({ value: s.name, label: statusWord(s.name) })),
    },
    { param: 'look', label: 'Look', any: 'Any look', options: options(known?.looks) },
    { param: 'category', label: 'Category', any: 'Any category', options: options(known?.categories), more: true },
  ]
  const search = { param: 'q', label: 'Search', placeholder: 'a name, a word it goes with' }
  const [params] = useSearchParams() // read only: the FilterBar writes these
  const chosen = chosenFilters(params, fields, [], search)

  const list = useInfiniteLoad({
    queryKey: [...keys.pictures, chosen],
    queryFn: ({ cursor, signal }) =>
      api.get('/api/pictures', {
        query: {
          q: chosen.q ?? '',
          status: chosen.status ?? null,
          look: chosen.look ?? null,
          category: chosen.category ?? null,
          after: cursor === undefined ? null : Number(cursor),
          limit: PAGE_SIZE,
        },
        signal,
      }),
    itemKey: (p: PictureSummary) => String(p.id),
    ...apiPage<PictureSummary>(),
  })

  return (
    <>
      <PageHeader title="Library" scope="Every picture Etch holds" finding={known ? { text: describeLibrary(known) } : undefined} />
      <FilterBar label="Narrow the pictures" fields={fields} search={search} />
      <InfiniteList
        state={list}
        label="Pictures"
        moreLabel="Show more pictures"
        scroll="page"
        listClassName="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6"
        skeleton={<TilesSkeleton />}
        moreSkeleton={<TilesSkeleton count={6} />}
        empty={
          <EmptyState title="No pictures match">
            Nothing in the library fits that search. Try fewer words, or ask for the picture on the Requests screen.
          </EmptyState>
        }
        end="That is every picture that fits."
      >
        {p => <Tile p={p} />}
      </InfiniteList>
    </>
  )
}
