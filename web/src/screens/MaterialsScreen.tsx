// The one question: "Which materials and PBR textures may models use?" URL-synced search, family, and status filters
// over the cached textured sample-block thumbnails; each tile opens `/materials/:id`.
import { useSearchParams } from 'react-router'
import { AssetLibrary, ButtonLink, EmptyState, PageHeader, useLoad } from 'strata-react'
import { api } from '../api'
import {
  describeMaterialLibrary,
  materialKeys,
  type MaterialOffer,
  type MaterialStatus,
  materialStatusWords,
  materialSwatchUrl,
} from '../materials'

export const MATERIAL_PAGE_SIZE = 48

const others: MaterialStatus[] = ['candidate', 'rejected']
const search = { param: 'q', label: 'Search', placeholder: 'brick, oak, steel' }

export function MaterialsScreen() {
  const [params] = useSearchParams()
  const status = (params.get('status') as MaterialStatus | null) ?? 'approved'
  const chosenFamily = params.get('family') ?? ''
  const facets = useLoad({ queryKey: materialKeys.facets, queryFn: () => api.get('/api/materials/facets') })
  const known = facets.status === 'ready' ? facets.data : undefined
  const statusFamilies = Object.keys(known?.families_by_status[status] ?? {})
  const familyNames = [...new Set(chosenFamily ? [...statusFamilies, chosenFamily] : statusFamilies)].sort()
  const fields = [
    {
      param: 'family',
      label: 'Family',
      any: 'Any family',
      options: familyNames.map(f => ({ value: f, label: f })),
    },
    {
      param: 'status',
      label: 'Status',
      any: materialStatusWords.approved,
      options: others.map(s => ({ value: s, label: materialStatusWords[s] })),
    },
  ]
  return (
    <>
      <PageHeader
        title="Materials"
        scope="Surface finishes and PBR textures for 3D models"
        finding={known ? { text: describeMaterialLibrary(known) } : undefined}
        actions={
          <ButtonLink to="/review?kind=materials" variant="outline">
            Review queue
          </ButtonLink>
        }
      />
      <AssetLibrary
        label="Materials"
        moreLabel="Show more materials"
        end="That is every material that fits."
        fields={fields}
        search={search}
        queryKey={[...materialKeys.materials, 'list']}
        load={({ chosen, cursor, signal }) =>
          api.get('/api/materials', {
            query: {
              q: chosen.q ?? '',
              family: chosen.family ?? '',
              status: (chosen.status as MaterialStatus | undefined) ?? 'approved',
              after: cursor === undefined ? null : Number(cursor),
              limit: MATERIAL_PAGE_SIZE,
            },
            signal,
          })
        }
        itemKey={(m: MaterialOffer) => String(m.id)}
        tile={m => ({
          to: `/materials/${m.id}`,
          image: materialSwatchUrl(m.id),
          name: m.variant || m.name,
          detail: m.textured ? `${m.family} · textured` : m.family,
        })}
        tileSize="lg"
        empty={<EmptyState title="No materials match">Nothing in the library fits. Try one plain word, such as brick or oak.</EmptyState>}
      />
    </>
  )
}
