import { describe, expect, it } from 'vite-plus/test'
import { materialsEmpty, materialsError, materialsLong } from '../../src/mocks/materials/handlers'
import { openApp, screen, waitFor, within } from '../utils/render'
import { server } from '../utils/server'

const list = () => screen.findByRole('list', { name: 'Materials' })
const tiles = async () => within(await list()).getAllByRole('link')

describe('Materials', () => {
  it('shows approved materials, filters by search/family/status, and opens a detail page', async () => {
    const { user, router } = openApp('/materials')
    expect(await screen.findByText('2 approved across 2 families (2 textured); 1 waiting for review.')).toBeInTheDocument()
    expect(await tiles()).toHaveLength(2)

    await user.type(screen.getByRole('searchbox', { name: 'Search' }), 'oak')
    await waitFor(async () => expect(await tiles()).toHaveLength(1))
    expect(router.state.location.search).toBe('?q=oak')

    await user.click((await tiles())[0]!)
    expect(router.state.location.pathname).toBe('/materials/2')
    expect(await screen.findByRole('heading', { level: 1, name: 'oak' })).toBeInTheDocument()
  })

  it('opens narrowed from URL params including untextured rejected materials', async () => {
    const first = openApp('/materials?family=stone&status=candidate')
    expect((await tiles()).map(t => t.getAttribute('href'))).toEqual(['/materials/3'])
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Status' })).toHaveDisplayValue('Waiting for a decision'))
    first.unmount()

    const second = openApp('/materials?status=rejected')
    expect(await screen.findByText('plain metal')).toBeInTheDocument()
    const familySelect = screen.getByRole('combobox', { name: 'Family' })
    await waitFor(() => expect(within(familySelect).getByRole('option', { name: 'metal' })).toBeInTheDocument())
    second.unmount()

    openApp('/materials?family=glass')
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Family' })).toHaveDisplayValue('glass'))
  })

  it('pages through a long materials library', async () => {
    server.use(...materialsLong)
    const { user } = openApp('/materials')
    expect(await tiles()).toHaveLength(48)
    await user.click(await screen.findByRole('button', { name: 'Show more materials' }))
    await waitFor(async () => expect(await tiles()).toHaveLength(50))
    expect(screen.getByText('That is every material that fits.')).toBeInTheDocument()
  })

  it('shows empty and error states', async () => {
    server.use(...materialsEmpty)
    openApp('/materials')
    expect(await screen.findByText(/There are no materials yet/)).toBeInTheDocument()
    expect(await screen.findByText('No materials match')).toBeInTheDocument()
  })

  it('shows a server error banner', async () => {
    server.use(materialsError)
    openApp('/materials')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
