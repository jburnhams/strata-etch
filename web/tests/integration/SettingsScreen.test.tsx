import { HttpResponse, http } from 'msw'
import { describe, expect, it } from 'vite-plus/test'
import { saveSettingsFails, settingsError } from '../../src/mocks/handlers'
import { openApp, screen, waitFor } from '../utils/render'
import { mock, server } from '../utils/server'

describe('Settings', () => {
  it('starts the form from what the server holds and saves a change', async () => {
    const { user } = openApp('/settings')
    const look = await screen.findByRole('textbox', { name: 'Default look' })
    expect(look).toHaveValue('noto')
    await user.clear(look)
    await user.type(look, 'lucide')
    await user.click(screen.getByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText('Saved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.settings).toEqual({
      default_look: 'lucide',
      cache_gb: '5',
      texture_size: '2048',
      texture_mb: '8',
      agent_url: '',
      agent_runs_url: '',
      author_model: '',
      judge_model: '',
      quake2_palette: '',
    })
  })

  it('says under the field what is wrong, saves nothing, and clears the message as it is fixed', async () => {
    const { user } = openApp('/settings')
    const look = await screen.findByRole('textbox', { name: 'Default look' })
    await user.clear(look)
    await user.click(screen.getByRole('button', { name: 'Save settings' }))
    expect(look).toHaveAccessibleDescription(/Enter the name of a look/)
    expect(look).toBeInvalid()
    expect(mock.settings.default_look).toBe('noto')
    await user.type(look, 'n')
    expect(look).not.toBeInvalid()
  })

  it('says why the server refused a change', async () => {
    server.use(
      http.put('*/api/settings', () => HttpResponse.json({ detail: 'default_look: no such look', payload: null }, { status: 400 })),
    )
    const { user } = openApp('/settings')
    await user.click(await screen.findByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText(/default_look: no such look\.? The settings were not changed\./)).toBeInTheDocument()
  })

  it('says what happened when saving fails', async () => {
    server.use(saveSettingsFails)
    const { user } = openApp('/settings')
    await user.click(await screen.findByRole('button', { name: 'Save settings' }))
    expect(await screen.findByText('The server could not answer (503). The settings were not changed.')).toBeInTheDocument()
  })

  it('keeps the tab in the URL, and the colour scheme choice changes the page', async () => {
    const { user, router } = openApp('/settings')
    await user.click(screen.getByRole('tab', { name: 'Appearance' }))
    expect(router.state.location.search).toBe('?tab=appearance')
    await user.click(screen.getByRole('radio', { name: 'Dark' }))
    await waitFor(() => expect(document.documentElement).toHaveClass('dark'))
  })

  it('opens on a tab from a link', () => {
    openApp('/settings?tab=appearance')
    expect(screen.getByRole('tab', { name: 'Appearance' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('radiogroup', { name: 'Colour scheme' })).toBeInTheDocument()
  })

  it('says the server could not answer', async () => {
    server.use(settingsError)
    openApp('/settings')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
