// The one question: "Of all the pictures of this, which do we use, and which for what?" Every picture side by
// side; a person approves, chooses the preferred one, and gives pictures tags an app can ask by.
import { useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { Link, useParams } from 'react-router'
import {
  AsyncButton,
  ButtonLink,
  DataView,
  EmptyState,
  Field,
  format,
  Input,
  PageHeader,
  Skeleton,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, type ConceptDetail, type ConceptPicture, type ConceptVariant, keys, pictureUrl, statusWord } from '../api'

export function describeChoice(c: ConceptDetail): string {
  if (c.pictures.length === 0) return 'No pictures yet.'
  const held = `${format.count(c.pictures.length, 'picture')}.`
  if (c.answer_id === null) return `${held} None is approved, so an app asking for it gets nothing.`
  return `${held} An app that asks for no look or tag gets #${c.answer_id}.`
}

/** The other words that get this concept: names merged into it, and everyday words that mean it. */
export function namesOf(c: ConceptDetail): string {
  const names = [...c.also, ...c.words]
  return names.length > 0 ? `also called ${names.join(', ')}` : ''
}

export function ConceptScreen() {
  const id = Number(useParams().id)
  const load = useLoad({ queryKey: keys.concept(id), queryFn: () => api.get('/api/concepts/{concept_id}', { path: { concept_id: id } }) })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<Skeleton className="h-64 w-full" />}
      empty={<EmptyState title="No such concept">The library has no concept with that number.</EmptyState>}
    >
      {c => (
        <div className="grid gap-6">
          <PageHeader
            title={c.name}
            scope={[c.subject_group, namesOf(c)].filter(Boolean).join(' · ')}
            finding={{ text: describeChoice(c) }}
          />
          {c.description && <p className="type-body">{c.description}</p>}
          <Variants c={c} />
          <ul aria-label="Pictures" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {c.pictures.map(p => (
              <PictureCard key={p.id} p={p} name={c.name} answers={p.id === c.answer_id} />
            ))}
          </ul>
          <ButtonLink to="/concepts" variant="outline">
            All concepts
          </ButtonLink>
        </div>
      )}
    </DataView>
  )
}

/** "with-face" as a person reads it. */
const words = (tag: string) => tag.replaceAll('-', ' ')

/** What stands in for a variant: its approved picture, one waiting, or nothing yet, which is a gap and not an error. */
export function describeVariant(v: ConceptVariant, pictures: ConceptPicture[]): string {
  if (v.picture_id !== null) return `#${v.picture_id}`
  const waiting = pictures.find(p => p.status === 'candidate' && p.picture_tags.includes(v.value))
  return waiting ? `#${waiting.id} to approve` : 'No picture yet'
}

function Variants({ c }: { c: ConceptDetail }) {
  if (c.variants.length === 0) return null
  return (
    <ul aria-label="Variants" className="flex flex-wrap gap-3">
      {c.variants.map(v => (
        <li key={`${v.facet} ${v.value}`} className="grid gap-1 rounded-surface border border-border px-3 py-2">
          <span className="type-caption text-muted-foreground">{words(v.facet)}</span>
          <span className="type-label">{words(v.value)}</span>
          <span className={v.picture_id === null ? 'type-caption text-warning' : 'type-caption text-muted-foreground'}>
            {describeVariant(v, c.pictures)}
          </span>
        </li>
      ))}
    </ul>
  )
}

/** Runs one write, then reads again everything it can change: a choice here moves other pictures and tiles too. */
function useChange(write: () => Promise<unknown>) {
  const queryClient = useQueryClient()
  return useAsyncAction(async () => {
    await write()
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: keys.concepts }),
      queryClient.invalidateQueries({ queryKey: keys.pictures }),
      queryClient.invalidateQueries({ queryKey: keys.system }),
    ])
  })
}

function PictureCard({ p, name, answers }: { p: ConceptPicture; name: string; answers: boolean }) {
  const path = { picture_id: p.id }
  const approve = useChange(() => api.post('/api/pictures/{picture_id}/approve', { path }))
  const prefer = useChange(() => api.post('/api/pictures/{picture_id}/prefer', { path }))
  const which = `#${p.id}`
  return (
    <li aria-label={`${which}, ${p.look_title}`} className="grid content-start gap-3 rounded-surface border border-border p-3">
      <img
        src={pictureUrl(p.id, 512)}
        alt={`${name}, ${which}`}
        width={256}
        height={256}
        loading="lazy"
        className="aspect-square w-full rounded-surface bg-card object-contain p-2"
      />
      <div className="grid gap-1">
        <Link to={`/pictures/${p.id}`} className="type-label">
          {which}, {p.look_title}
        </Link>
        <span className={p.status === 'candidate' ? 'type-caption text-warning' : 'type-caption text-muted-foreground'}>
          {[statusWord(p.status), p.preferred ? 'Preferred' : '', answers && !p.preferred ? 'Used by default' : '']
            .filter(Boolean)
            .join(' · ')}
        </span>
      </div>
      <Tags key={p.picture_tags.join(' ')} p={p} />
      <div>
        {p.status === 'approved' && !p.preferred && (
          <AsyncButton
            variant="outline"
            phase={prefer.phase}
            error={prefer.error}
            onClick={() => void prefer.run()}
            labels={{ idle: `Prefer ${which}`, pending: 'Saving…', done: 'Preferred' }}
          />
        )}
        {(p.status === 'candidate' || p.status === 'superseded') && (
          <AsyncButton
            variant="outline"
            phase={approve.phase}
            error={approve.error}
            onClick={() => void approve.run()}
            labels={{ idle: `Approve ${which}`, pending: 'Approving…', done: 'Approved' }}
          />
        )}
      </div>
    </li>
  )
}

function Tags({ p }: { p: ConceptPicture }) {
  const [text, setText] = useState(p.picture_tags.join(', '))
  const save = useChange(() => api.put('/api/pictures/{picture_id}/tags', { path: { picture_id: p.id }, json: { tags: text.split(',') } }))
  const onSubmit = (event: FormEvent) => {
    event.preventDefault()
    void save.run()
  }
  return (
    <form onSubmit={onSubmit} className="grid gap-2">
      <Field label={`Tags for #${p.id}`} hint="Commas between, such as side view, flying" error={save.error}>
        <Input value={text} onChange={event => setText(event.target.value)} autoComplete="off" />
      </Field>
      {text !== p.picture_tags.join(', ') && (
        <AsyncButton
          type="submit"
          variant="outline"
          phase={save.phase}
          labels={{ idle: `Save tags for #${p.id}`, pending: 'Saving…', done: 'Saved' }}
        />
      )}
    </form>
  )
}
