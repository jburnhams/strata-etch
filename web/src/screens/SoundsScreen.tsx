// The one question: "Do we have a sound for this thing and action, and is it approved?" The finding
// counts sounds and actions (and how many wait for review); URL-synced filters narrow the list by
// words, family, action and status; each row plays the WAV in place and opens its detail screen.
import {
  apiPage,
  Button,
  ButtonLink,
  EmptyState,
  Field,
  format,
  InfiniteList,
  Input,
  NativeSelect,
  PageHeader,
  Skeleton,
  TextLink,
  useInfiniteLoad,
  useLoad,
  useSearchParam,
} from 'strata-react'
import { api } from '../api'
import {
  assetLink,
  describeSoundLibrary,
  familyWord,
  formatDuration,
  soundKeys,
  type SoundStatus,
  soundStatusWords,
  type SoundSummary,
  soundWavUrl,
} from '../sounds'

/** Sounds per page: enough for a quick scan while keeping the first load light. */
export const SOUND_PAGE_SIZE = 48

const statuses: SoundStatus[] = ['approved', 'candidate', 'rejected', 'superseded']

export function SoundsScreen() {
  const facets = useLoad({ queryKey: soundKeys.facets, queryFn: () => api.get('/api/sounds/facets') })
  const actions = useLoad({ queryKey: soundKeys.actions, queryFn: () => api.get('/api/sounds/actions') })
  const [q, setQ] = useSearchParam<string>('q', { default: '' })
  const [family, setFamily] = useSearchParam<string>('family', { default: '' })
  const [action, setAction] = useSearchParam<string>('action', { default: '' })
  const [status, setStatus] = useSearchParam<SoundStatus | 'all'>('status', {
    default: 'approved',
    parse: raw => raw === 'all' || statuses.includes(raw as SoundStatus),
  })

  const list = useInfiniteLoad({
    queryKey: [...soundKeys.sounds, 'list', q, family, action, status],
    queryFn: ({ cursor, signal }) =>
      api.get('/api/sounds', {
        query: {
          q,
          family,
          action,
          status: status === 'all' ? null : status,
          after: cursor === undefined ? null : Number(cursor),
          limit: SOUND_PAGE_SIZE,
        },
        signal,
      }),
    itemKey: (s: SoundSummary) => String(s.id),
    ...apiPage<SoundSummary>(),
  })

  const known = facets.status === 'ready' ? facets.data : undefined
  const actionList = actions.status === 'ready' ? actions.data : []

  return (
    <>
      <PageHeader
        title="Sounds"
        scope="Audio clips for things, actions and animations"
        finding={known ? { text: describeSoundLibrary(known) } : undefined}
        actions={
          <div className="flex flex-wrap gap-3">
            <ButtonLink to="/sounds/review" variant="outline">
              Review queue
            </ButtonLink>
            <ButtonLink to="/sounds/requests" variant="outline">
              Requests
            </ButtonLink>
          </div>
        }
      />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Search">
          <Input type="search" value={q} placeholder="cat, meow, sway" onChange={e => setQ(e.target.value)} autoComplete="off" />
        </Field>
        <Field label="Family">
          <NativeSelect value={family} onChange={e => setFamily(e.target.value)}>
            <option value="">Any family</option>
            {(known?.families ?? []).map(f => (
              <option key={f.name} value={f.name}>
                {familyWord(f.name)}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Action">
          <NativeSelect value={action} onChange={e => setAction(e.target.value)}>
            <option value="">Any action</option>
            {actionList.map(a => (
              <option key={a.id} value={a.id}>
                {a.word}
              </option>
            ))}
          </NativeSelect>
        </Field>
        <Field label="Status">
          <NativeSelect value={status} onChange={e => setStatus(e.target.value as SoundStatus | 'all')}>
            {statuses.map(s => (
              <option key={s} value={s}>
                {soundStatusWords[s]}
              </option>
            ))}
            <option value="all">Any status</option>
          </NativeSelect>
        </Field>
      </div>
      <InfiniteList
        state={list}
        label="Sounds"
        moreLabel="Show more sounds"
        scroll="page"
        listClassName="grid gap-0 divide-y divide-border"
        skeleton={<SoundsSkeleton />}
        moreSkeleton={<SoundsSkeleton rows={2} />}
        empty={
          <EmptyState title="No sounds match">Nothing in the library fits those filters. Try clearing one or requesting it.</EmptyState>
        }
        end="That is every sound that fits."
      >
        {s => <SoundRow s={s} />}
      </InfiniteList>
    </>
  )
}

export function SoundRow({ s }: { s: SoundSummary }) {
  const asset = assetLink(s)
  const meta = [
    familyWord(s.family),
    formatDuration(s.duration_s),
    soundStatusWords[s.status],
    s.preferred ? 'Preferred' : '',
    s.clip ? `clip ${s.clip}` : '',
    s.tags.join(', '),
  ]
    .filter(Boolean)
    .join(' · ')
  return (
    <div className="flex flex-wrap items-center gap-4 py-3 type-body-sm">
      <Button size="sm" variant="outline" onPress={() => void new Audio(soundWavUrl(s.id)).play()}>
        Play {s.name} {s.action}
      </Button>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <TextLink to={`/sounds/${s.id}`} className="font-medium">
            {s.name} — {s.action}
          </TextLink>
          {asset && <TextLink to={asset.to}>{asset.label}</TextLink>}
        </div>
        <span className="block truncate text-muted-foreground">{meta}</span>
      </div>
      <span className="hidden shrink-0 text-right text-muted-foreground tabular-nums sm:block">#{format.integer(s.id)}</span>
    </div>
  )
}

function SoundsSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="grid gap-3" aria-hidden>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-4 py-2">
          <Skeleton className="h-8 w-28" />
          <Skeleton className="h-8 flex-1" />
        </div>
      ))}
    </div>
  )
}
