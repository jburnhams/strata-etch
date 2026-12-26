// The one question: "Do we have a picture of this, and is it approved?" The finding says how many
// pictures there are and how many wait for approval; then the search and the narrowing (all held in
// the URL, so a link opens the same view: ?q=pet&status=candidate), then the pictures as a grid of
// tiles that opens each one. The bar, the tiles and the paging are strata-react's AssetLibrary, which
// strata-threedee's library of 3D models uses too.
import { AssetLibrary, EmptyState, format, PageHeader, useLoad } from 'strata-react'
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

/** What a picture can have besides its drawing: the search parameter, its name, and the two answers. */
const features = [
  ['moving', 'Moving parts', 'Has moving parts', 'No moving parts'],
  ['recolour', 'Recolouring', 'Can be recoloured', 'Fixed colours'],
  ['animated', 'Animation', 'Animated', 'Not animated'],
  ['sound', 'Sound', 'Has a sound', 'No sound'],
  ['physics', 'Physics', 'Has physics', 'No physics'],
] as const

const answer = (chosen: string | undefined) => (chosen === 'yes' || chosen === 'no' ? chosen : null)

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
    ...features.map(([param, label, yes, no], i) => ({
      param,
      label,
      any: 'Either',
      options: [
        { value: 'yes', label: yes },
        { value: 'no', label: no },
      ],
      more: i > 0,
    })),
  ]
  return (
    <>
      <PageHeader title="Library" scope="Every picture Etch holds" finding={known ? { text: describeLibrary(known) } : undefined} />
      <AssetLibrary<PictureSummary>
        label="Pictures"
        moreLabel="Show more pictures"
        end="That is every picture that fits."
        fields={fields}
        search={{ param: 'q', label: 'Search', placeholder: 'a name, a word it goes with' }}
        queryKey={keys.pictures}
        load={({ chosen, cursor, signal }) =>
          api.get('/api/pictures', {
            query: {
              q: chosen.q ?? '',
              status: chosen.status ?? null,
              look: chosen.look ?? null,
              category: chosen.category ?? null,
              moving: answer(chosen.moving),
              recolour: answer(chosen.recolour),
              animated: answer(chosen.animated),
              sound: answer(chosen.sound),
              physics: answer(chosen.physics),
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
          <EmptyState title="No pictures match">
            Nothing in the library fits that search. Try fewer words, or ask for the picture on the Requests screen.
          </EmptyState>
        }
      />
    </>
  )
}
