// The one question: "Is the app healthy, and will its disk hold?" The read is strata-python's
// shared GET /api/system (every strata app answers it alike: version, commit, start time, each
// folder with its disk) plus this app's own numbers. The finding answers with the home disk's state, from the same thresholds the meter draws; then the next questions in order:
// how full is the disk and what is it full of (a Meter with named thresholds, a CompositionBar
// with its table), what is running (Status words, never colour alone), and where to go next
// (LinkCards). The read is polled (usePoll, with a PauseButton) and drawn by strata-react's SystemPanel
// (server, folders with their disk, services), so a poll that fails keeps the last readings on screen
// with a stale notice; the app adds only what is its own: the pictures count and what the disk is full of.
import {
  CompositionBar,
  crossedThreshold,
  format,
  LinkCard,
  LinkCardList,
  type MeterThreshold,
  PageHeader,
  PauseButton,
  SystemPanel,
  usePoll,
  useLoad,
} from 'strata-react'
import { api, type Folder, keys, type SystemStatus } from '../api'

/** One set of thresholds for the data disk, as shares of its size, named in the app's words. */
export const diskThresholds: MeterThreshold[] = [
  { at: 0.8, tone: 'warning', label: 'Filling up' },
  { at: 0.95, tone: 'danger', label: 'Nearly full' },
]

/** "301.6 GB of 512 GB": both in the larger figure's unit, so they read as one comparison. */
export function ofSize(used: number, size: number) {
  const unit = format.byteUnit(size)
  return `${format.bytes(used, unit)} of ${format.bytes(size, unit)}`
}

/** The disk a folder is on, in bytes: its size and what is used of it. */
export type Disk = { size: number; used: number; free: number }

/** The home folder's disk (where the settings and the SQLite database live), or undefined when the
 *  server could not read it (the folder is not made yet and nothing above it exists). */
export function homeDisk(s: SystemStatus): Disk | undefined {
  const home = s.folders?.find((f: Folder) => f.name === 'home')
  if (home?.total_bytes == null || home.free_bytes == null) return undefined
  return { size: home.total_bytes, used: home.total_bytes - home.free_bytes, free: home.free_bytes }
}

/** The page's finding, from the disk the home folder is on. When the latest poll failed, it says so first and reads the disk as old news. */
export function describeDisk(s: SystemStatus, answering = true): string {
  const disk = homeDisk(s)
  if (!disk) return answering ? 'Everything is running. The data disk could not be read.' : 'The server is not answering.'
  const share = disk.used / disk.size
  const crossed = crossedThreshold(share, diskThresholds)
  const left = `${format.bytes(disk.free)} free`
  if (!answering) return `The server is not answering. When last read, the data disk was ${format.percent(share)} full, with ${left}.`
  if (!crossed) return `Everything is running. The data disk is ${format.percent(share)} full, with ${left}.`
  return crossed.tone === 'danger'
    ? `The data disk is ${format.percent(share)} full, with ${left}. Free space before pictures stop saving.`
    : `The data disk is ${format.percent(share)} full, with ${left}. Nothing needs doing yet.`
}

export function SystemScreen() {
  const poll = usePoll({ every: 60_000 })
  const load = useLoad({ queryKey: keys.system, queryFn: () => api.get('/api/system') as Promise<SystemStatus>, poll })
  // Readings kept from an earlier poll are still shown, but the server is not answering now.
  const answering = !(load.status === 'ready' && load.stale)
  const data = load.status === 'ready' ? load.data : undefined
  const disk = data && homeDisk(data)

  return (
    <>
      <PageHeader
        title="System"
        scope="This computer, checked every minute"
        finding={data ? { text: describeDisk(data, answering) } : undefined}
      />
      <div className="grid gap-10">
        <PauseButton poll={poll} />
        <SystemPanel
          load={load}
          thresholds={diskThresholds}
          facts={
            data
              ? [
                  { term: 'Pictures', value: <span className="tabular-nums">{format.integer(data.pictures)}</span> },
                  { term: 'Approved', value: <span className="tabular-nums">{format.integer(data.approved)}</span> },
                  { term: 'Requests', value: <span className="tabular-nums">{format.integer(data.requests)}</span> },
                ]
              : []
          }
        />
        {data && disk && (
          <section aria-labelledby="full" className="grid max-w-xl gap-3">
            <h2 id="full" className="type-heading">
              What the disk is full of
            </h2>
            <CompositionBar
              label={`${format.bytes(disk.size)} in all`}
              parts={[
                { key: 'app', label: 'This app’s data', value: data.home_bytes },
                { key: 'other', label: 'Everything else', value: Math.max(0, disk.used - data.home_bytes) },
              ]}
              total={disk.size}
              restLabel="Free"
              formatValue={v => format.bytes(v)}
            />
          </section>
        )}
        <section aria-labelledby="next" className="grid gap-3">
          <h2 id="next" className="type-heading">
            Go to
          </h2>
          <LinkCardList label="Places to go from here">
            <LinkCard to="/settings" title="Settings" description="Choose the default look, or light or dark." />
            <LinkCard
              href={api.url('/api/docs')}
              title="API reference"
              description="Every endpoint the server answers, with a form to try each one."
            />
            <LinkCard
              href={api.url('/api/health')}
              title="Health check"
              description="The JSON a monitor polls to see that the server is up."
            />
          </LinkCardList>
        </section>
      </div>
    </>
  )
}
