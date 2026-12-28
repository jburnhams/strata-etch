import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vite-plus/test'
import { openApp, screen, waitFor } from '../utils/render'
import { server } from '../utils/server'

describe('Materials', () => {
  it('lists every material and shows the chosen one large', async () => {
    const { user } = openApp('/materials')
    await user.click(await screen.findByRole('button', { name: 'leather' }))
    expect(screen.getByRole('heading', { level: 2, name: 'leather' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'steel' }))
    expect(screen.getByText(/A plain colour, with no surface/)).toBeInTheDocument()
  })

  it('reviews a material as a ball with its surface on', async () => {
    server.use(
      http.get('*/api/review', () => HttpResponse.json([{ kind: 'materials', label: 'Materials', waiting: 1 }])),
      http.get('*/api/review/materials', () =>
        HttpResponse.json({
          items: [{ id: 1, title: 'oak', detail: 'wood', preview: 'surface', src: '/api/materials/1/ball.glb', link: '/materials' }],
          next: null,
          total: null,
        }),
      ),
    )
    openApp('/review?kind=materials')
    expect(await screen.findByRole('heading', { level: 2, name: 'oak' })).toBeInTheDocument()
    // jsdom has no WebGL, so the viewer keeps the ball's still.
    await waitFor(() => expect(document.querySelector('img[src$="/api/materials/1/ball.png"]')).not.toBeNull(), { timeout: 5000 })
  })

  it('filters by words and by family', async () => {
    const { user } = openApp('/materials')
    await user.type(await screen.findByRole('searchbox', { name: 'Search' }), 'stee')
    expect(screen.queryByRole('button', { name: 'leather' })).not.toBeInTheDocument()
    await user.selectOptions(screen.getByRole('combobox', { name: 'Family' }), 'leather')
    expect(screen.getByText('No material matches.')).toBeInTheDocument()
  })

  it('says when none is waiting', async () => {
    openApp('/materials?status=candidate')
    expect(await screen.findByText('Nothing is waiting for a decision.')).toBeInTheDocument()
  })
})
