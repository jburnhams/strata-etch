// The one question: "Which things do we have pictures of, and where is there a choice to make?" Concepts by
// name, narrowed (in the URL) to those with several pictures, one waiting or a variant missing; each opens its own page.
import { Link, useSearchParams } from 'react-router'
import { apiPage, chosenFilters, EmptyState, FilterBar, format, InfiniteList, PageHeader, Skeleton, useInfiniteLoad } from 'strata-react'
import { api, type ConceptSummary, keys, pictureUrl } from '../api'

export const PAGE_SIZE = 48

const fields = [
  {
    param: 'show',
    label: 'Show',
    any: 'Every concept',
    options: [
      { value: 'several', label: 'With several pictures' },
      { value: 'waiting', label: 'With a picture to approve' },
      { value: 'gaps', label: 'Missing a variant' },
    ],
  },
]
const search = { param: 'q', label: 'Search', placeholder: 'such as aeroplane' }

/** What a concept holds, in a line: its pictures, and how many wait. */
export function describeConcept(c: Pick<ConceptSummary, 'pictures' | 'waiting'>): string {
  const held = format.count(c.pictures, 'picture')
  return c.waiting === 0 ? held : `${held}, ${format.integer(c.waiting)} to approve`
}

function Tile({ c }: { c: ConceptSummary }) {
  return (
    <Link
      to={`/concepts/${c.id}`}
      className="grid justify-items-center gap-2 rounded-surface border border-border p-3 hover:bg-muted"
      aria-label={`${c.name}, ${describeConcept(c)}`}
    >
      {c.picture_id === null ? (
        <span className="size-16" />
      ) : (
        <img src={pictureUrl(c.picture_id, 128)} alt="" width={64} height={64} loading="lazy" className="size-16 object-contain" />
      )}
      <span className="type-body-sm text-center">{c.name}</span>
      <span className={c.waiting === 0 ? 'type-caption text-muted-foreground' : 'type-caption text-warning'}>{describeConcept(c)}</span>
    </Link>
  )
}

function TilesSkeleton() {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6" aria-hidden>
      {Array.from({ length: 12 }, (_, i) => (
        <Skeleton key={i} className="h-32 w-full" />
      ))}
    </div>
  )
}

export function ConceptsScreen() {
  const [params] = useSearchParams() // read only: the FilterBar writes these
  const chosen = chosenFilters(params, fields, [], search)
  const show = (['several', 'waiting', 'gaps'] as const).find(s => s === chosen.show) ?? null
  const q = chosen.q ?? ''
  const list = useInfiniteLoad({
    queryKey: [...keys.concepts, 'list', q, show],
    queryFn: ({ cursor, signal }) => api.get('/api/concepts', { query: { q, show, after: cursor ?? null, limit: PAGE_SIZE }, signal }),
    itemKey: (c: ConceptSummary) => String(c.id),
    ...apiPage<ConceptSummary>(),
  })
  return (
    <>
      <PageHeader title="Concepts" scope="Each thing Etch has pictures of, with all of them together" />
      <FilterBar label="Narrow the concepts" fields={fields} search={search} />
      <InfiniteList
        state={list}
        label="Concepts"
        moreLabel="Show more concepts"
        scroll="page"
        listClassName="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6"
        skeleton={<TilesSkeleton />}
        moreSkeleton={<TilesSkeleton />}
        empty={<EmptyState title="No concepts match">Try fewer words, or show every concept.</EmptyState>}
        end="That is every concept that fits."
      >
        {c => <Tile c={c} />}
      </InfiniteList>
    </>
  )
}
