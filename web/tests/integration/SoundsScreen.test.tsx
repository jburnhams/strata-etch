import { describe, expect, it, vi } from 'vite-plus/test'
import { soundsEmpty, soundsError, soundsLong } from '../../src/mocks/sounds/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

const list = () => screen.findByRole('list', { name: 'Sounds' })
const items = async () => within(await list()).getAllByRole('listitem')

describe('Sounds', () => {
  it('lists approved sounds, plays one, and links to detail and linked visual assets', async () => {
    const play = vi.spyOn(HTMLMediaElement.prototype, 'play').mockResolvedValue()
    const { user, router } = openApp('/sounds')
    expect(await screen.findByText(/^7\ssounds across 5\sactions\. 2 still to review\.$/)).toBeInTheDocument()
    expect(await items()).toHaveLength(3)
    expect(screen.getByRole('link', { name: 'Picture #1' })).toHaveAttribute('href', '/pictures/1')
    expect(screen.getByRole('link', { name: 'Model #3' })).toHaveAttribute('href', '/models/3')
    await user.click(screen.getByRole('button', { name: 'Play cat meow' }))
    expect((play.mock.contexts[0] as HTMLMediaElement).getAttribute('src')).toBe('/api/sounds/1.wav')
    play.mockRestore()
    await user.click(screen.getByRole('link', { name: 'cat — meow' }))
    expect(router.state.location.pathname).toBe('/sounds/1')
  })

  it('filters by search, family, action and status in the URL', async () => {
    const { user, router } = openApp('/sounds')
    await items()
    await screen.findByRole('option', { name: 'Nature' })
    await screen.findByRole('option', { name: 'creak' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Status' }), 'all')
    await waitFor(async () => expect(await items()).toHaveLength(7))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Family' }), 'nature')
    await waitFor(async () => expect(await items()).toHaveLength(1))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Action' }), 'creak')
    await user.type(screen.getByRole('searchbox', { name: 'Search' }), 'sway')
    await waitFor(async () => expect(await items()).toHaveLength(1))
    expect(router.state.location.search).toContain('family=nature')
    expect(router.state.location.search).toContain('action=creak')
    expect(router.state.location.search).toContain('q=sway')
  })

  it('opens narrowed by status from the URL', async () => {
    openApp('/sounds?status=candidate')
    expect(await items()).toHaveLength(2)
    expect(screen.getByRole('combobox', { name: 'Status' })).toHaveDisplayValue('Waiting for a decision')
  })

  it('pages a long sound library', async () => {
    server.use(...soundsLong)
    const { user } = openApp('/sounds')
    expect(await items()).toHaveLength(48)
    for (const count of [96, 100]) {
      await user.click(await screen.findByRole('button', { name: 'Show more sounds' }))
      await waitFor(async () => expect(await items()).toHaveLength(count))
    }
    expect(screen.getByText('That is every sound that fits.')).toBeInTheDocument()
  })

  it('shows empty and error states cleanly', async () => {
    server.use(...soundsEmpty)
    const empty = openApp('/sounds')
    expect(await screen.findByText(/^There are no sounds yet\./)).toBeInTheDocument()
    expect(await screen.findByText('No sounds match')).toBeInTheDocument()
    empty.unmount()

    server.use(soundsError)
    openApp('/sounds')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
