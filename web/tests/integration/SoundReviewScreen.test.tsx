import { delay, http, HttpResponse } from 'msw'
import { expectOneFilledButton } from 'strata-react/testing'
import { describe, expect, it } from 'vite-plus/test'
import { longSounds } from '../../src/mocks/sounds/fixtures'
import { soundMock, soundPage, soundRejectFails, soundsEmpty } from '../../src/mocks/sounds/handlers'
import { openApp, screen, waitFor } from '../utils/render'
import { server } from '../utils/server'

describe('Sound review screen', () => {
  it('approves, rejects, undoes, skips and replays skipped sounds with keyboard shortcuts', { timeout: 15_000 }, async () => {
    const first = openApp('/sounds/review')
    expect(await screen.findByRole('heading', { level: 2, name: 'duck — quack' })).toBeInTheDocument()
    expectOneFilledButton()
    await first.user.click(screen.getByRole('button', { name: 'Approve' }))
    expect(await screen.findByRole('heading', { level: 2, name: 'cat — meow' })).toBeInTheDocument()
    expect(await screen.findByRole('link', { name: 'Take #1' })).toHaveAttribute('href', '/sounds/1')
    await first.user.keyboard('a')
    await waitFor(() => expect(soundMock.sounds.find(s => s.id === 4)?.status).toBe('approved'))
    await first.user.keyboard('u')
    first.unmount()
    soundMock.sounds = soundMock.sounds.map(s => (s.id === 4 ? { ...s, status: 'candidate' } : s))
    const reopened = openApp('/sounds/review')
    expect(await reopened.findByRole('heading', { level: 2, name: 'duck — quack' })).toBeInTheDocument()
    await reopened.user.click(reopened.getByRole('button', { name: 'Approve' }))
    expect(await reopened.findByRole('heading', { level: 2, name: 'cat — meow' })).toBeInTheDocument()
    const leaving = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(leaving)
    expect(leaving.defaultPrevented).toBe(true)
    await reopened.user.keyboard('u')
    expect(await reopened.findByRole('heading', { level: 2, name: 'duck — quack' })).toBeInTheDocument()

    await reopened.user.selectOptions(reopened.getByRole('combobox', { name: 'Reason, if rejecting' }), 'incorrect')
    await reopened.user.type(reopened.getByRole('textbox', { name: 'In your own words (optional)' }), 'Wrong bird')
    reopened.getByRole('textbox', { name: 'In your own words (optional)' }).blur()
    await reopened.user.click(reopened.getByRole('button', { name: 'Reject' }))
    expect(await reopened.findByRole('heading', { level: 2, name: 'cat — meow' })).toBeInTheDocument()
    await reopened.user.keyboard('a')
    await waitFor(() => expect(soundMock.sounds.find(s => s.id === 4)?.status).toBe('rejected'))
    expect(soundMock.decisions[4].at(-1)).toMatchObject({ reason: 'incorrect', note: 'Wrong bird' })
    await reopened.user.keyboard('u')
    await reopened.user.keyboard('s')
    await reopened.user.click(await reopened.findByRole('button', { name: 'Go through them again' }))
    expect(await reopened.findByRole('heading', { level: 2, name: 'cat — meow' })).toBeInTheDocument()
  })

  it('brings a failed decision back into the queue and shows linked assets', async () => {
    soundMock.sounds = soundMock.sounds.map(s => (s.id === 2 ? { ...s, status: 'candidate' } : s))
    server.use(soundRejectFails)
    const { user } = openApp('/sounds/review')
    expect(await screen.findByRole('heading', { level: 2, name: 'frog — croak' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Picture #1' })).toHaveAttribute('href', '/pictures/1')
    await user.keyboard('r')
    await user.keyboard('a')
    expect(await screen.findByText(/frog — croak is back in the queue/)).toBeInTheDocument()
    await user.keyboard('u')
  })

  it('tops up from the next page, shows the waiting skeleton, and handles empty queues', { timeout: 15_000 }, async () => {
    soundMock.sounds = longSounds.slice(0, 26).map(s => ({ ...s, status: 'candidate' }))
    const paged = openApp('/sounds/review')
    for (const s of soundMock.sounds.slice(0, 25)) {
      await screen.findByRole('heading', { level: 2, name: `${s.name} — ${s.action}` })
      await paged.user.keyboard('s')
    }
    expect(await screen.findByRole('heading', { level: 2, name: 'creature 26 — croak' })).toBeInTheDocument()
    paged.unmount()

    server.use(
      http.get('*/api/sounds', ({ request }) =>
        new URL(request.url).searchParams.has('after') ? delay('infinite') : HttpResponse.json(soundPage(request.url, soundMock.sounds)),
      ),
    )
    const waiting = openApp('/sounds/review')
    await screen.findByRole('heading', { level: 2, name: 'creature 1 — meow' })
    for (const _ of soundMock.sounds.slice(0, 24)) await waiting.user.keyboard('s')
    expect(waiting.container.querySelector('[aria-hidden]')).toBeInTheDocument()
    waiting.unmount()

    server.use(...soundsEmpty)
    openApp('/sounds/review')
    expect(await screen.findByText('All decided')).toBeInTheDocument()
  })
})
