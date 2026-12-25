// The one question: "Which things have more than one model to choose between?" Those with models waiting come first;
// each opens its models side by side.
import { DataView, EmptyState, format, PageHeader, TileGrid, TileGridSkeleton, useLoad } from 'strata-react'
import { api } from '../api'
import { type Contested, keys, stillUrl } from '../models'

const words = (t: Contested) => `${format.count(t.models, 'model')}${t.waiting ? `, ${t.waiting} waiting` : ''}`

export function ContestedScreen() {
  const load = useLoad({ queryKey: keys.contested, queryFn: () => api.get('/api/compare') })
  const things = load.status === 'ready' ? load.data : undefined
  return (
    <>
      <PageHeader
        title="Compare"
        scope="Things with more than one model"
        finding={things ? { text: `${format.count(things.length, 'thing')} to choose a model for.` } : undefined}
      />
      <DataView
        state={load}
        isEmpty={found => found.length === 0}
        skeleton={<TileGridSkeleton />}
        empty={<EmptyState title="Nothing to compare">Every thing in the library has one model at most.</EmptyState>}
      >
        {found => (
          <TileGrid
            label="Things with more than one model"
            items={found}
            itemKey={t => t.name}
            itemLabel={t => `${t.name}, ${words(t)}`}
            href={t => `/models/compare/${t.ids[0]}`}
            renderImage={t => <img src={stillUrl(t.ids[0])} alt="" loading="lazy" className="size-full object-contain" />}
            caption={t => t.name}
            detail={words}
          />
        )}
      </DataView>
    </>
  )
}
