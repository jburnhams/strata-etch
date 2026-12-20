import { HttpResponse, http } from 'msw'
import { createQueryClient } from 'strata-react'
import { afterEach, describe, expect, it, vi } from 'vite-plus/test'
import { keys } from '../../src/api'
import { systemStatus } from '../../src/mocks/fixtures'
import { systemError, systemNearlyFull, systemUnread } from '../../src/mocks/handlers'
import { openApp, screen, waitFor } from '../utils/render'
import { server } from '../utils/server'

describe('System', () => {
  it('answers with the data disk and shows what fills it', async () => {
    openApp('/system')
    expect(await screen.findByText(/^Everything is running\. The data disk is 59% full/)).toBeInTheDocument()
    const meter = screen.getByRole('meter', { name: 'home folder disk space used' })
    expect(meter).toHaveAttribute('aria-valuenow', String(512e9 - 210.4e9))
    expect(screen.getByRole('table', { name: /in all/ })).toHaveTextContent('This app’s data')
    expect(screen.getByText('/home/ada/.app')).toBeInTheDocument()
    expect(screen.getByText('1427b94c0ffe')).toBeInTheDocument() // the source commit the server runs
  })

  it('names the threshold a nearly full disk has crossed, and what to do', async () => {
    server.use(systemNearlyFull)
    openApp('/system')
    expect(await screen.findByText(/Free space before greetings stop saving/)).toBeInTheDocument()
    expect(screen.getByText('Nearly full')).toBeInTheDocument()
  })

  it('says so when the disk could not be read, and when the server runs from an installed package', async () => {
    server.use(systemUnread)
    openApp('/system')
    expect(await screen.findByText('Everything is running. The data disk could not be read.')).toBeInTheDocument()
    expect(screen.queryByRole('meter')).toBeNull()
    expect(screen.getByText('Installed package')).toBeInTheDocument()
  })

  it('links to settings in the app and to the API outside it', async () => {
    openApp('/system')
    expect(
      await screen.findByRole('link', {
        name: /^Settings/,
        description: /Change the default greeting and how greetings end/,
      }),
    ).toHaveAttribute('href', '/settings')
    expect(screen.getByRole('link', { name: /API reference/ })).toHaveAttribute('href', '/api/docs')
  })

  it('says the server could not answer', async () => {
    server.use(systemError)
    openApp('/system')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})

describe('System, polling', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  it('reads every minute, stops while paused, and reads at once when resumed', async () => {
    let reads = 0
    server.use(
      http.get('*/api/system', () => {
        reads++
        return HttpResponse.json(systemStatus)
      }),
    )
    vi.useFakeTimers({ shouldAdvanceTime: true })
    const { user } = openApp('/system', { user: { advanceTimers: vi.advanceTimersByTime } })
    expect(await screen.findByText(/^Updated /)).toBeInTheDocument()
    const first = reads
    await vi.advanceTimersByTimeAsync(61_000)
    await waitFor(() => expect(reads).toBe(first + 1)) // the poll reads again after its interval
    const pause = screen.getByRole('button', { name: 'Pause updates' })
    await user.click(pause)
    expect(pause).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText(/^Paused\. Last updated /)).toBeInTheDocument()
    await vi.advanceTimersByTimeAsync(180_000)
    expect(reads).toBe(first + 1) // three intervals went by while paused and nothing was read
    await user.click(pause)
    expect(pause).toHaveAttribute('aria-pressed', 'false')
    await waitFor(() => expect(reads).toBeGreaterThan(first + 1)) // resuming reads at once
  })
})

describe('System, when a poll fails after a good one', () => {
  it('keeps the last readings and says how old they are', async () => {
    const client = createQueryClient({ defaultOptions: { queries: { retry: false } } })
    client.setQueryData(keys.system, systemStatus, { updatedAt: Date.UTC(2026, 10, 9, 8, 50) })
    server.use(systemError)
    openApp('/system', { client })
    expect(await screen.findByText(/These readings are from (\w+ )?08:50\./)).toBeInTheDocument()
    expect(screen.getByText(/^The server is not answering\. When last read/)).toBeInTheDocument()
    expect(screen.getByRole('meter', { name: 'home folder disk space used' })).toBeInTheDocument()
  })
})
