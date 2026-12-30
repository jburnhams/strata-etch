import { describe, expect, it } from 'vite-plus/test'
import { openApp, screen, waitFor, within } from '../utils/render'

describe('Browse', () => {
  it('walks from the whole library into a category, keeping where you are in the URL', async () => {
    const { user, router } = openApp('/browse')
    const categories = await screen.findByRole('list', { name: 'Categories' })
    await user.click(within(categories).getByRole('link', { name: /Living things/ }))
    await waitFor(() => expect(router.state.location.search).toBe('?node=living&fold=24'))
    const grid = await screen.findByRole('list', { name: 'Pictures' })
    expect(within(grid).getAllByRole('link').length).toBeGreaterThan(0)
    expect(
      within(screen.getByRole('navigation', { name: 'Where you are' })).getByRole('link', { name: 'Living things' }),
    ).toBeInTheDocument()
  })
})
