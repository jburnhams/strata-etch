// The one question: "What materials are there, and what does each look like?" Every look as a ball with its surface on;
// one chosen (?look=) is shown large, to turn round. Candidates are decided on the Review page.
import {
  Button,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  NativeSelect,
  PageHeader,
  Skeleton,
  TextLink,
  ToggleGroup,
  useLoad,
  useSearchParam,
} from 'strata-react'
import { api } from '../api'
import { MaterialBall } from './MaterialBall'

const statuses = [
  { value: 'approved', label: 'Approved' },
  { value: 'candidate', label: 'Waiting' },
  { value: 'rejected', label: 'Rejected' },
] as const
type Status = (typeof statuses)[number]['value']

export function MaterialsScreen() {
  const [status] = useSearchParam<Status>('status', { default: 'approved' })
  const [look, setLook] = useSearchParam<string>('look', { default: '' })
  const [words, setWords] = useSearchParam<string>('q', { default: '' })
  const [family, setFamily] = useSearchParam<string>('family', { default: '' })
  const looks = useLoad({
    queryKey: ['materials', status],
    queryFn: () => api.get('/api/materials', { query: { status } }),
  })
  const all = looks.status === 'ready' ? looks.data : []
  const families = [...new Set([...all.map(m => m.family), ...(family ? [family] : [])])].sort()
  const matches = all.filter(
    m => (!family || m.family === family) && `${m.name} ${m.family}`.toLowerCase().includes(words.trim().toLowerCase()),
  )
  return (
    <div className="grid gap-6">
      <PageHeader title="Materials" finding={{ text: 'What a part of a model can be made of.' }} />
      <ToggleGroup label="Status" param="status" options={[...statuses]} className="justify-self-start" />
      <div className="flex flex-wrap gap-3">
        <Field label="Search">
          <Input type="search" value={words} autoComplete="off" onChange={e => setWords(e.target.value)} />
        </Field>
        <Field label="Family">
          <NativeSelect value={family} onChange={e => setFamily(e.target.value)}>
            <option value="">All families</option>
            {families.map(f => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </NativeSelect>
        </Field>
      </div>
      <DataView
        state={looks}
        isEmpty={found => found.length === 0}
        skeleton={<Skeleton className="aspect-square w-full max-w-xl" />}
        empty={
          <EmptyState title="No materials here">
            {status === 'candidate' ? (
              'Nothing is waiting for a decision.'
            ) : (
              <TextLink to="/review?kind=materials">Review materials</TextLink>
            )}
          </EmptyState>
        }
      >
        {found => {
          const chosen = found.find(m => String(m.id) === look)
          return (
            <div className="grid gap-6">
              {chosen && (
                <div className="grid max-w-xl gap-2">
                  <h2 className="type-heading">{chosen.name}</h2>
                  <p className="type-body-sm text-muted-foreground">
                    {chosen.family}. Metal {format.share(chosen.metallic)}, roughness {format.share(chosen.roughness)}.
                    {chosen.textured ? '' : ' A plain colour, with no surface.'}
                  </p>
                  <MaterialBall key={chosen.id} src={`/api/materials/${chosen.id}/ball.glb`} label={chosen.name} />
                </div>
              )}
              {matches.length === 0 && <p className="type-body-sm text-muted-foreground">No material matches.</p>}
              <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
                {matches.map(m => (
                  <li key={m.id} className="grid justify-items-center gap-1">
                    <img
                      src={api.url(`/api/materials/${m.id}/ball.png`)}
                      alt=""
                      loading="lazy"
                      className="aspect-square w-full rounded-surface border border-border bg-white object-contain"
                    />
                    <Button variant="ghost" aria-pressed={chosen?.id === m.id} onClick={() => setLook(String(m.id))}>
                      {m.name}
                    </Button>
                  </li>
                ))}
              </ul>
            </div>
          )
        }}
      </DataView>
    </div>
  )
}
