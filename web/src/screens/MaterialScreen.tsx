// The one question: "Is this material look ready for models to use?" Shows the textured 3D sample block (in any look),
// download links for the sample GLB and PNG swatch, approve/reject/reopen actions, the API example, and PBR metadata.
import { useQueryClient } from '@tanstack/react-query'
import { useParams } from 'react-router'
import {
  ButtonLink,
  DataView,
  EmptyState,
  format,
  PageHeader,
  PropertyList,
  ReviewActions,
  type ReviewAction,
  Skeleton,
  TextLink,
  useLoad,
} from 'strata-react'
import { api, keys as appKeys } from '../api'
import {
  backendWords,
  describeMaterial,
  type MaterialAction,
  type MaterialDetail,
  materialGlbUrl,
  materialKeys,
  materialStatusWords,
  materialSwatchUrl,
  materialUsagePath,
} from '../materials'
import { keys as modelKeys } from '../models'
import { LookChoice, useLookChoice } from './LookChoice'
import { MaterialLook } from './MaterialLook'

export function MaterialScreen() {
  const id = Number(useParams().id)
  const load = useLoad({
    queryKey: materialKeys.material(id),
    queryFn: () => api.get('/api/materials/{look_id}', { path: { look_id: id } }),
  })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<MaterialSkeleton />}
      empty={<EmptyState title="No such material">The library has no material with that number.</EmptyState>}
    >
      {m => <MaterialView key={m.id} m={m} />}
    </DataView>
  )
}

function MaterialSkeleton() {
  return (
    <div className="grid gap-8" aria-hidden>
      <Skeleton className="h-16 w-64" />
      <Skeleton className="aspect-square w-full max-w-md" />
    </div>
  )
}

function MaterialView({ m }: { m: MaterialDetail }) {
  const choice = useLookChoice(m.id)
  const look = choice.drawn?.name ?? choice.plain
  return (
    <div className="grid gap-8">
      <PageHeader
        title={m.variant || m.name}
        scope={`${materialStatusWords[m.status]} · ${m.family}`}
        finding={{ text: describeMaterial(m) }}
      />
      <div className="grid items-start gap-8 md:grid-cols-2">
        <div className="grid min-w-0 gap-3">
          <LookChoice choice={choice} />
          <MaterialLook id={m.id} look={look} label={m.name} />
          <div className="flex flex-wrap gap-3">
            <ButtonLink href={materialGlbUrl(m.id)} download={`${m.name}.glb`} variant="outline">
              Download sample GLB
            </ButtonLink>
            <ButtonLink href={materialSwatchUrl(m.id)} download={`${m.name}.png`} variant="outline">
              Download preview PNG
            </ButtonLink>
          </div>
        </div>
        <div className="grid gap-8">
          <Decide m={m} />
          <section aria-labelledby="use-material" className="grid gap-3">
            <h2 id="use-material" className="type-heading">
              Use it in an app
            </h2>
            <p className="type-body-sm text-muted-foreground">
              Ask for this material on any model&rsquo;s main part or by part name (
              <code className="type-body-sm">material.&lt;part&gt;=</code>).
            </p>
            <code className="overflow-x-auto rounded-control bg-muted p-3 type-body-sm">GET {materialUsagePath(m)}</code>
            <TextLink to="/models">Browse models to try it on</TextLink>
          </section>
          <PropertyList
            label="About this material"
            items={[
              { term: 'Family', value: m.family },
              { term: 'Status', value: materialStatusWords[m.status] },
              { term: 'Base colour', value: m.colour },
              { term: 'Metallic', value: format.decimal(m.metallic) },
              { term: 'Roughness', value: format.decimal(m.roughness) },
              { term: 'Surface', value: backendWords[m.backend] },
              { term: 'Recipe', value: m.recipe },
              ...(m.credit ? [{ term: 'Scanned from', value: m.credit }] : []),
              { term: 'Added', value: format.dateTime(m.created_at) },
            ]}
          />
        </div>
      </div>
    </div>
  )
}

function Decide({ m }: { m: MaterialDetail }) {
  const queryClient = useQueryClient()
  const decide = async (action: ReviewAction) => {
    const now = await api.post('/api/materials/{look_id}/decision', {
      path: { look_id: m.id },
      json: { action: action as MaterialAction, note: '' },
    })
    queryClient.setQueryData(materialKeys.material(m.id), now)
    void queryClient.invalidateQueries({ queryKey: materialKeys.materials })
    void queryClient.invalidateQueries({ queryKey: appKeys.review })
    void queryClient.invalidateQueries({ queryKey: modelKeys.models })
  }
  return <ReviewActions label={`Decide about ${m.name}`} status={m.status} preferred onDecide={decide} />
}
