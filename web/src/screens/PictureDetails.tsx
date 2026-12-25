// What is known about one picture, in the sections the picture's own screen and the review screen both show.
import { DataView, EmptyState, format, PropertyList, Skeleton, useLoad } from 'strata-react'
import { api, keys, orMissing, pictureUrl, type CheckOut, type DecisionOut, type PictureDetail, reasonWord, statusWord } from '../api'

function describeRegion(region: NonNullable<PictureDetail['regions']>[number]): string {
  if (region.shape === 'rect') return `rect ${region.x0},${region.y0} to ${region.x1},${region.y1}`
  if (region.shape === 'circle') return `circle at ${region.x},${region.y}, radius ${region.r}`
  if (region.points) return `${region.points.length} polygon points`
  return 'polygon (points not supplied)'
}

export function Provenance({ p }: { p: PictureDetail }) {
  return (
    <PropertyList
      label="Where it came from"
      items={[
        { term: 'Look', value: p.look_title },
        { term: 'Licence', value: p.licence },
        { term: 'Attribution', value: orMissing(p.attribution) },
        { term: 'Origin', value: p.origin },
        { term: 'Source', value: p.source_ref },
        { term: 'Category', value: orMissing(p.category) },
        { term: 'Also called', value: orMissing(p.plural) },
        { term: 'Goes with', value: orMissing(p.tags.join(', ')) },
        { term: 'Tags', value: orMissing(p.picture_tags.join(', ')) },
        { term: 'Added', value: format.dateTime(p.created) },
        { term: 'SVG SHA-256', value: p.svg_sha256 },
      ]}
    />
  )
}

export function Others({ p }: { p: PictureDetail }) {
  if (p.others.length === 0) return null
  return (
    <section aria-labelledby="others" className="grid gap-2">
      <h2 id="others" className="type-heading">
        Already approved for this concept
      </h2>
      <ul className="flex flex-wrap gap-4">
        {p.others.map(other => (
          <li key={other.id} className="grid justify-items-center gap-1">
            <img
              src={pictureUrl(other.id, 256)}
              alt={`${p.name} in ${other.look}`}
              width={128}
              height={128}
              className="size-32 rounded-surface border border-border bg-card object-contain p-2"
            />
            <a href={api.url(`/pictures/${other.id}`)} className="type-body-sm">
              #{other.id}, {other.look}
            </a>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** A brief is read in full: a node, not a string, which the list would cut to one line. `null` prints as missing. */
const full = (text: string) => (text.trim() ? <span className="whitespace-pre-wrap break-words">{text}</span> : null)

export function Brief({ p }: { p: PictureDetail }) {
  return (
    <section aria-labelledby="structured-brief" className="grid gap-2">
      <h2 id="structured-brief" className="type-heading">
        Structured brief
      </h2>
      {p.spec ? (
        <PropertyList
          label="Specification"
          items={[
            { term: 'Spec version', value: p.spec_version },
            { term: 'Kind', value: p.spec.kind },
            { term: 'Description', value: full(p.spec.alt) },
            { term: 'Labels', value: full(p.spec.labels.join(', ')) },
            { term: 'Relations', value: full(p.spec.relations.join('\n')) },
            { term: 'Forbidden', value: full(p.spec.forbidden.join('\n')) },
            { term: 'Elements', value: full(p.spec.elements.map(element => JSON.stringify(element)).join('\n')) },
            { term: 'Canvas', value: full(Object.keys(p.spec.canvas).length ? JSON.stringify(p.spec.canvas) : '') },
          ]}
        />
      ) : (
        <p className="type-body-sm text-muted-foreground">
          This picture has no immutable structured brief attached. Ordinary imported icons do not need one.
        </p>
      )}
    </section>
  )
}

export function Regions({ p }: { p: PictureDetail }) {
  return (
    <section aria-labelledby="regions" className="grid gap-2">
      <h2 id="regions" className="type-heading">
        Hit regions
      </h2>
      {p.regions?.length ? (
        <ul className="grid gap-1">
          {p.regions.map(region => (
            <li key={region.id}>
              {region.label}: {describeRegion(region)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="type-body-sm text-muted-foreground">No interactive hit regions. Ordinary imported illustrations do not need them.</p>
      )}
    </section>
  )
}

export function DrawingSection({ d }: { d: NonNullable<PictureDetail['drawing']> }) {
  return (
    <section aria-labelledby="drawing" className="grid gap-2">
      <h2 id="drawing" className="type-heading">
        How it was drawn
      </h2>
      <PropertyList
        label="How it was drawn"
        items={[
          { term: 'Drawing job', value: `#${d.job_id}` },
          { term: 'Drawn by', value: d.author_model },
          { term: 'Judged by', value: d.judge_model },
          { term: 'Cost', value: `$${d.cost_usd.toFixed(4)}` },
          {
            term: 'Agent run',
            value: d.agent_run_url ? (
              <a href={d.agent_run_url} target="_blank" rel="noreferrer">
                Run {d.agent_run_id} in strata-agent
              </a>
            ) : (
              orMissing(d.agent_run_id === null ? '' : `Run ${d.agent_run_id}`)
            ),
          },
        ]}
      />
    </section>
  )
}

const verdictWords: Record<string, string> = {
  matches: 'Matches the concept',
  'looks-like-other': 'Looks more like something else',
  unclear: 'Unclear',
}

export function CheckSection({ id }: { id: number }) {
  const load = useLoad({
    queryKey: keys.check(id),
    // A picture nobody has checked yet answers null: DataView's empty state, while a real failure still shows as one.
    queryFn: () => api.get('/api/pictures/{picture_id}/check', { path: { picture_id: id } }).then(c => (c ? [c] : [])),
  })
  return (
    <section aria-labelledby="library-check" className="grid gap-2">
      <h2 id="library-check" className="type-heading">
        Library check
      </h2>
      <DataView
        state={load}
        isEmpty={kept => kept.length === 0}
        skeleton={<Skeleton className="h-16 w-full" />}
        empty={<EmptyState title="No check">The library has not checked this picture yet.</EmptyState>}
      >
        {(kept: CheckOut[]) =>
          kept.map(c => (
            <PropertyList
              key={c.picture_id}
              label="Library check"
              items={[
                { term: 'Verdict', value: verdictWords[c.verdict] ?? c.verdict },
                { term: 'Closest concept', value: `${c.best_concept ?? 'none'}, score ${c.best_score ?? 'none'}` },
                {
                  term: 'Its own concept',
                  value: c.own_score === null ? 'No reference picture yet' : `score ${c.own_score.toFixed(2)}, rank ${c.own_rank}`,
                },
              ]}
            />
          ))
        }
      </DataView>
    </section>
  )
}

/** Whether the agent that drew the picture knows of a decision, for a person who wonders why it keeps drawing it so. */
function toldWord(told: NonNullable<DecisionOut['told']>, answer: string): string {
  if (told === 'sent') return 'Told'
  if (told === 'replaced') return 'Not told: replaced by a later decision'
  if (told === 'refused') return `Refused it. ${answer}`
  return answer ? `Not told yet, trying again. ${answer}` : 'Not told yet'
}

export function History({ id }: { id: number }) {
  const load = useLoad({
    queryKey: keys.decisions(id),
    queryFn: () => api.get('/api/pictures/{picture_id}/decisions', { path: { picture_id: id } }),
  })
  return (
    <section aria-labelledby="decision-history" className="grid gap-3">
      <h2 id="decision-history" className="type-heading">
        Decision history
      </h2>
      <DataView
        state={load}
        isEmpty={(events: DecisionOut[]) => events.length === 0}
        skeleton={<Skeleton className="h-20 w-full" />}
        empty={
          <EmptyState title="No recorded decisions">
            Imported approval is not an invented review. New decisions and restarts appear here with their source and notes.
          </EmptyState>
        }
      >
        {(events: DecisionOut[]) => (
          <ol className="grid gap-3">
            {events.map((event, index) => (
              <li key={`${event.picture_id}-${event.created}-${index}`} className="grid gap-1">
                <h3 className="type-label">
                  {statusWord(event.status)} on {format.dateTime(event.created)}
                </h3>
                <PropertyList
                  label={`${statusWord(event.status)} on ${format.dateTime(event.created)}`}
                  items={[
                    { term: 'By', value: event.actor },
                    ...(event.reason ? [{ term: 'Reason', value: reasonWord(event.reason) }] : []),
                    { term: 'Note', value: event.note || 'No note was recorded.' },
                    ...(event.told ? [{ term: 'strata-agent', value: toldWord(event.told, event.answer) }] : []),
                  ]}
                />
              </li>
            ))}
          </ol>
        )}
      </DataView>
    </section>
  )
}
