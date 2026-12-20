// The one question: "Is this the picture we want, and may it be used?" The finding says which it is
// (approved or not) and since when; the picture comes large, then where it came from (look,
// licence, source), then the one decision: Approve while it is not approved, Unapprove after. The
// approval is a button that goes Approving… then Approved, and it changes the library's counts, so
// both reads are invalidated. The one filled button is the approval; unapproving steps down to outline.
import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { useParams } from 'react-router'
import {
  AsyncButton,
  ButtonLink,
  DataView,
  EmptyState,
  format,
  PageHeader,
  PropertyList,
  Skeleton,
  useAsyncAction,
  useLoad,
} from 'strata-react'
import { api, keys, orMissing, pictureUrl, type PictureDetail, statusWord } from '../api'

/** The page's finding: the decision as it stands. */
export function describePicture(p: PictureDetail): string {
  const word = p.status === 'approved' ? 'Approved' : 'Not approved'
  return p.decided ? `${word} on ${format.dateTime(p.decided)}.` : `${word}: imported with the library, no decision made here yet.`
}

export function PictureScreen() {
  const id = Number(useParams().id)
  const load = useLoad({ queryKey: keys.picture(id), queryFn: () => api.get('/api/pictures/{picture_id}', { path: { picture_id: id } }) })
  return (
    <DataView
      state={load}
      isEmpty={() => false}
      skeleton={<PictureSkeleton />}
      empty={<EmptyState title="No such picture">The library has no picture with that number.</EmptyState>}
    >
      {p => <PictureView p={p} />}
    </DataView>
  )
}

function PictureSkeleton() {
  return (
    <div className="grid gap-6" aria-hidden>
      <Skeleton className="h-8 w-48" />
      <Skeleton className="size-64" />
      <Skeleton className="h-(--control-h) w-32" />
    </div>
  )
}

function PictureView({ p }: { p: PictureDetail }) {
  const queryClient = useQueryClient()
  const approved = p.status === 'approved'
  // The decision being made, kept while it runs and after: the picture's status flips as soon as the read
  // comes back, and the button must keep saying the verb it was pressed for ("Unapproving…", "Unapproved").
  const [unapproving, setUnapproving] = useState(approved)
  const verb = useRef(approved) // read by the request, which runs before this render's state is seen
  const decide = useAsyncAction(async () => {
    await api.post(verb.current ? '/api/pictures/{picture_id}/unapprove' : '/api/pictures/{picture_id}/approve', {
      path: { picture_id: p.id },
    })
    await queryClient.invalidateQueries({ queryKey: keys.pictures })
    await queryClient.invalidateQueries({ queryKey: keys.system })
  })

  return (
    <>
      <PageHeader
        title={p.name}
        scope={`${statusWord(p.status)} · ${p.look_title}`}
        finding={{ text: describePicture(p) }}
        actions={
          <AsyncButton
            variant={approved ? 'outline' : 'default'}
            phase={decide.phase}
            error={decide.error}
            onClick={() => {
              verb.current = approved
              setUnapproving(approved)
              void decide.run()
            }}
            labels={
              (decide.phase === 'idle' ? approved : unapproving)
                ? { idle: 'Unapprove', pending: 'Unapproving…', done: 'Unapproved' }
                : { idle: 'Approve', pending: 'Approving…', done: 'Approved' }
            }
          />
        }
      />
      {decide.phase === 'error' && <p className="type-body-sm text-danger">{decide.error} The decision was not saved.</p>}
      <img
        src={pictureUrl(p.id, 512)}
        alt={p.name}
        width={256}
        height={256}
        className="size-64 rounded-surface border border-border bg-card object-contain p-4"
      />
      <PropertyList
        label="Where it came from"
        items={[
          { term: 'Look', value: p.look_title },
          { term: 'Licence', value: p.licence },
          { term: 'Source', value: p.source_ref },
          { term: 'Category', value: orMissing(p.category) },
          { term: 'Also called', value: orMissing(p.plural) },
          { term: 'Goes with', value: orMissing(p.tags.join(', ')) },
          { term: 'Added', value: format.dateTime(p.created) },
        ]}
      />
      <ButtonLink to="/" variant="outline">
        Back to the library
      </ButtonLink>
    </>
  )
}
