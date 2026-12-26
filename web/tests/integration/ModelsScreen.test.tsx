import { describe, expect, it } from 'vite-plus/test'
import { modelsEmpty, modelsLong, modelsError } from '../../src/mocks/models/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

const list = () => screen.findByRole('list', { name: 'Models' })
const tiles = async () => within(await list()).getAllByRole('link')

describe('Models', () => {
  it('shows the approved models and opens one', async () => {
    const { user, router } = openApp('/models')
    expect(await screen.findByText(/^5\smodels of 3\sthings, from 2\spacks\.$/)).toBeInTheDocument()
    expect(await tiles()).toHaveLength(5)
    await user.click(screen.getByRole('link', { name: 'tree, autumn' }))
    expect(router.state.location.pathname).toBe('/models/2')
    expect(await screen.findByRole('heading', { level: 1, name: 'tree, autumn' })).toBeInTheDocument()
  })

  it('searches by any name a thing goes by, held in the URL', async () => {
    const { user, router } = openApp('/models')
    await tiles()
    await user.type(screen.getByRole('searchbox', { name: 'Search' }), 'pillow')
    await waitFor(async () => expect(await tiles()).toHaveLength(1))
    expect(screen.getByRole('link', { name: 'cushion, household' })).toBeInTheDocument()
    expect(router.state.location.search).toBe('?q=pillow')
  })

  it('opens narrowed from a link', async () => {
    openApp('/models?category=plant&pack=low-poly&status=rejected')
    expect((await tiles()).map(t => t.getAttribute('href'))).toEqual(['/models/7'])
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Status' })).toHaveDisplayValue('Rejected'))
  })

  it('reads a long library a page at a time', async () => {
    server.use(...modelsLong)
    const { user } = openApp('/models')
    expect(await tiles()).toHaveLength(48)
    for (const n of [96, 100]) {
      await user.click(await screen.findByRole('button', { name: 'Show more models' }))
      await waitFor(async () => expect(await tiles()).toHaveLength(n))
    }
    expect(screen.getByText('That is every model that fits.')).toBeInTheDocument()
  })

  it('says how to fill an empty library, and when nothing fits', async () => {
    server.use(...modelsEmpty)
    openApp('/models')
    expect(await screen.findByText(/^There are no models yet\./)).toBeInTheDocument()
    expect(await screen.findByText('No models match')).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(modelsError)
    openApp('/models')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
