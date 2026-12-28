import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vite-plus/test'
import { materialDecisionFails, materialMock } from '../../src/mocks/materials/handlers'
import { openApp, screen, waitFor } from '../utils/render'
import { server } from '../utils/server'

describe('Material detail screen', () => {
  it('shows metadata, usage path, download links, and look selector for a textured material', async () => {
    openApp('/materials/1')
    expect(await screen.findByRole('heading', { level: 1, name: 'brick' })).toBeInTheDocument()
    expect(screen.getByText('Procedural PBR')).toBeInTheDocument()
    expect(screen.getByText('procedural:brick')).toBeInTheDocument()
    expect(screen.getByText('GET /api/v1/models/<name>/model.glb?material=brick&texture=512')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Download sample GLB' })).toHaveAttribute(
      'href',
      expect.stringContaining('/api/materials/1/swatch.glb'),
    )
    expect(screen.getByRole('link', { name: 'Download preview PNG' })).toHaveAttribute(
      'href',
      expect.stringContaining('/api/materials/1/swatch.png'),
    )
  })

  it('says where a scanned surface came from', async () => {
    const credit = 'https://example.org/a/oak (CC0-1.0)'
    server.use(http.get('*/api/materials/:id', () => HttpResponse.json({ ...materialMock.items[0], backend: 'scanned', credit })))
    openApp('/materials/1')
    expect(await screen.findByText(credit)).toBeInTheDocument()
  })

  it('approves, reopens, and rejects a material and surfaces server failures', async () => {
    const { user } = openApp('/materials/3')
    expect(await screen.findByRole('heading', { level: 1, name: 'asphalt' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(screen.getByText(/Apps may ask for “asphalt”/)).toBeInTheDocument())

    await user.click(await screen.findByRole('button', { name: 'Put back to waiting' }, { timeout: 4000 }))
    await waitFor(() => expect(screen.getByText(/No one has decided on it yet/)).toBeInTheDocument())

    server.use(materialDecisionFails)
    await user.click(await screen.findByRole('button', { name: 'Reject' }, { timeout: 4000 }))
    expect(await screen.findByText(/Nothing was changed/)).toBeInTheDocument()
  })

  it('falls back to the cached PNG swatch when viewed or looks requests fail', async () => {
    server.use(http.get('*/api/v1/materials/:id/viewed', () => new HttpResponse(null, { status: 503 })))
    const first = openApp('/materials/1')
    expect(await screen.findByRole('img', { name: 'brick' })).toHaveAttribute('src', expect.stringContaining('/api/materials/1/swatch.png'))
    first.unmount()

    server.resetHandlers()
    server.use(http.get('*/api/v1/looks', () => new HttpResponse(null, { status: 503 })))
    openApp('/materials/1')
    expect(await screen.findByRole('img', { name: 'brick' })).toHaveAttribute('src', expect.stringContaining('/api/materials/1/swatch.png'))
  })

  it('shows server 404 alert for an unknown material id', async () => {
    openApp('/materials/999')
    expect(await screen.findByRole('alert')).toHaveTextContent('There is no material look 999.')
  })
})
