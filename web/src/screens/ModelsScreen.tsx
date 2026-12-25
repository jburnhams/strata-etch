// The one question: "Is there a model of this?" The finding says how many there are; then the search and the
// narrowing (all held in the URL, so a link opens the same view: ?q=bread&pack=low-poly), then the models as a grid
// of stills that open each one. Stills, not live viewers: a browser allows about sixteen WebGL views at once. The
// library is read a page at a time after the last model held, so a decision between pages cannot make one skip.
import { AssetLibrary, ButtonLink, EmptyState, format, PageHeader, useLoad } from 'strata-react'
import { api } from '../api'
import { type Facets, keys, type ModelSummary, type Status, statusWords, stillUrl } from '../models'

/** Models per page: a few screens' worth of tiles, small enough that the first page is quick. */
export const MODEL_PAGE_SIZE = 48

/** The page's finding: how many models, of how many things, from how many packs. */
export function describeLibrary(f: Facets): string {
  if (f.models === 0) return 'There are no models yet. Run “etch models import” to fill it with the packs it knows.'
  const packs = f.packs.filter(p => p.models > 0).length
  return `${format.count(f.models, 'model')} of ${format.count(f.concepts, 'thing')}, from ${format.count(packs, 'pack')}.`
}

// Approved is what an app is given, so it is what the page shows until a person asks for the rest.
const others: Status[] = ['candidate', 'rejected', 'superseded']
const search = { param: 'q', label: 'Search', placeholder: 'a name, or a word it goes with' }

export function ModelsScreen() {
  const facets = useLoad({ queryKey: keys.facets, queryFn: () => api.get('/api/models/facets') })
  const known = facets.status === 'ready' ? facets.data : undefined
  const fields = [
    {
      param: 'category',
      label: 'Category',
      any: 'Any category',
      options: Object.keys(known?.categories ?? {}).map(c => ({ value: c, label: c })),
    },
    { param: 'pack', label: 'Pack', any: 'Any pack', options: (known?.packs ?? []).map(p => ({ value: p.slug, label: p.title })) },
    { param: 'status', label: 'Status', any: statusWords.approved, options: others.map(s => ({ value: s, label: statusWords[s] })) },
  ]
  return (
    <>
      <PageHeader
        title="Models"
        scope="3D models anyone may use, by name"
        finding={known ? { text: describeLibrary(known) } : undefined}
        actions={
          <ButtonLink to="/models/compare" variant="outline">
            Compare
          </ButtonLink>
        }
      />
      <AssetLibrary
        label="Models"
        moreLabel="Show more models"
        end="That is every model that fits."
        fields={fields}
        search={search}
        queryKey={[...keys.models, 'list']}
        load={({ chosen, cursor, signal }) =>
          api.get('/api/models', {
            query: {
              q: chosen.q ?? '',
              category: chosen.category ?? '',
              pack: chosen.pack ?? '',
              status: (chosen.status as Status | undefined) ?? 'approved',
              after: cursor === undefined ? null : Number(cursor),
              limit: MODEL_PAGE_SIZE,
            },
            signal,
          })
        }
        itemKey={(m: ModelSummary) => String(m.id)}
        tile={m => ({ to: `/models/${m.id}`, image: stillUrl(m.id), name: m.name, detail: m.variant || m.category })}
        tileSize="lg"
        empty={<EmptyState title="No models match">Nothing in the library fits. Try one plain word, such as chair or bread.</EmptyState>}
      />
    </>
  )
}
