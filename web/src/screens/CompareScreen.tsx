// The one question: "Which of these should be given for this thing?" Every model of one thing side by side, turning and
// zooming together so the same part of each is looked at, with what tells them apart and the decisions under each.
// The model in the address is only the way in: its thing decides what is shown.
import { useQueryClient } from '@tanstack/react-query'
import { lazy, Suspense, useState } from 'react'
import { useParams } from 'react-router'
import {
  DataView,
  EmptyState,
  format,
  PageHeader,
  PropertyList,
  ReviewActions,
  Skeleton,
  TextLink,
  ToggleGroup,
  useLoad,
  useSearchParam,
} from 'strata-react'
import { api } from '../api'
import { type Action, type Candidate, fullName, glbUrl, keys, type Look, looks, statusWords, stillUrl } from '../models'
import { sizeWords } from './ModelScreen'
import type { ModelViewerProps } from 'strata-react/model'

const ModelViewer = lazy(() => import('strata-react/model').then(m => ({ default: m.ModelViewer })))

/** How many are drawn live: a browser allows only so many 3D views at once. The rest are pictures. */
export const LIVE = 8

/** "3 models of tree; 1 is waiting for a decision." */
export function describeCandidates(found: Candidate[]): string {
  const waiting = found.filter(c => c.status === 'candidate').length
  const all = `${format.count(found.length, 'model')} of ${found[0].name}`
  if (found.length === 1) return `${all}: nothing to compare it with.`
  return waiting ? `${all}; ${waiting} waiting for a decision.` : `${all}, all decided.`
}

export function CompareScreen() {
  const id = Number(useParams().id)
  const load = useLoad({
    queryKey: keys.candidates(id),
    queryFn: () => api.get('/api/models/{model_id}/candidates', { path: { model_id: id } }),
  })
  return (
    <DataView
      state={load}
      isEmpty={found => found.length === 0}
      skeleton={<Skeleton className="h-64 w-full" />}
      empty={<EmptyState title="No such model">The library has no model with that number.</EmptyState>}
    >
      {found => <Compared key={id} found={found} />}
    </DataView>
  )
}

function Compared({ found }: { found: Candidate[] }) {
  const [look] = useSearchParam<Look>('look', { default: 'standard', parse: raw => looks.some(l => l.value === raw) })
  // Undefined until one is moved, so each opens on the viewer's own view; a new look opens on its own again (flat is
  // seen square on).
  const [held, setHeld] = useState<{ look: Look; view: ModelViewerProps['view'] }>()
  const view = held?.look === look ? held.view : undefined
  return (
    <div className="grid gap-8">
      <PageHeader title={`Compare ${found[0].name}`} finding={{ text: describeCandidates(found) }} />
      <ToggleGroup label="Look" param="look" options={looks} className="justify-self-start" />
      <ul className="grid gap-8 sm:grid-cols-2 lg:grid-cols-3">
        {found.map((c, i) => (
          <li key={c.id} className="grid min-w-0 content-start gap-3">
            <h2 className="type-heading">
              <TextLink to={`/models/${c.id}`}>
                {fullName(c)}, {c.pack_title}
              </TextLink>
            </h2>
            <p className="type-body-sm text-muted-foreground">
              {statusWords[c.status]}
              {c.answers && ', given for this name'}
            </p>
            {i < LIVE ? (
              <Suspense fallback={<Skeleton className="aspect-square w-full" />}>
                <ModelViewer
                  src={glbUrl(c.id)}
                  still={stillUrl(c.id, look === 'realistic' ? 'standard' : look)}
                  look={look}
                  label={`${fullName(c)}, ${c.pack_title}`}
                  view={view}
                  onViewChange={v => setHeld({ look, view: v })}
                />
              </Suspense>
            ) : (
              <img src={stillUrl(c.id, look)} alt="" loading="lazy" className="aspect-square w-full object-contain" />
            )}
            <Decide c={c} />
            <PropertyList
              label={`About ${fullName(c)}, ${c.pack_title}`}
              items={[
                { term: 'Width, height, depth', value: sizeWords(c) },
                { term: 'Triangles', value: format.integer(c.triangles) },
                { term: 'File', value: format.bytes(c.size_bytes) },
                { term: 'Made by', value: c.author },
              ]}
            />
          </li>
        ))}
      </ul>
    </div>
  )
}

function Decide({ c }: { c: Candidate }) {
  const queryClient = useQueryClient()
  const decide = async (action: Action) => {
    await api.post('/api/models/{model_id}/decision', { path: { model_id: c.id }, json: { action, note: '' } })
    // One choice un-chooses another, so every candidate is read again.
    await queryClient.invalidateQueries({ queryKey: keys.models })
  }
  const given = c.preferred || (c.answers && !c.variant)
  return (
    <ReviewActions label={`Decide about ${fullName(c)}, ${c.pack_title}`} status={c.status} preferred={given} onDecide={decide} quiet />
  )
}
