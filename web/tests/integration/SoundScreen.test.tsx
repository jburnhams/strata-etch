import { expectOneFilledButton } from 'strata-react/testing'
import { describe, expect, it } from 'vite-plus/test'
import { soundApproveFails, soundError, soundMock, soundRejectFails } from '../../src/mocks/sounds/handlers'
import { openApp, screen, waitFor } from '../utils/render'
import { server } from '../utils/server'

describe('Sound', () => {
  it('shows the sound metadata, v1 lookup path, linked model, sibling takes and history', async () => {
    openApp('/sounds/3')
    expect(await screen.findByRole('heading', { level: 1, name: 'tree — creak' })).toBeInTheDocument()
    expect(screen.getByText('Approved take for “tree” / “creak”.')).toBeInTheDocument()
    expect(screen.getByText('GET /api/v1/sounds/best.wav?name=tree&action=creak&asset_id=3&clip=sway')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Model #3' })).toHaveAttribute('href', '/models/3')
    expect(screen.getByRole('link', { name: 'Download WAV' })).toHaveAttribute('href', '/api/sounds/3.wav')
    expect(screen.getByRole('button', { name: 'Prefer this take' })).toBeInTheDocument()
    expectOneFilledButton()
  })

  it('approves, prefers, reopens and edits tags', async () => {
    const { user } = openApp('/sounds/5')
    expect(await screen.findByText('No one has decided on this take yet, so no app is given it.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Take #1' })).toHaveAttribute('href', '/sounds/1')
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('Approved take for “cat” / “meow”.')).toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'Prefer this take' }))
    expect(await screen.findByText('Preferred take for “cat” / “meow”.')).toBeInTheDocument()
    const tags = screen.getByRole('textbox', { name: 'Tags' })
    await user.type(tags, 'gentle, warm')
    await user.click(screen.getByRole('button', { name: 'Save tags' }))
    await waitFor(() => expect(soundMock.sounds.find(s => s.id === 5)?.tags).toEqual(['gentle', 'warm']))
    await user.click(screen.getByRole('button', { name: 'Put back to waiting' }))
    expect(await screen.findByText('No one has decided on this take yet, so no app is given it.')).toBeInTheDocument()
  })

  it('rejects a waiting sound with a reason and note, and supports cancel', async () => {
    const { user } = openApp('/sounds/4')
    await user.click(await screen.findByRole('button', { name: 'Reject' }))
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('combobox', { name: 'Reason' })).toBeNull()
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    await user.selectOptions(screen.getByRole('combobox', { name: 'Reason' }), 'unclear')
    await user.type(screen.getByRole('textbox', { name: 'In your own words (optional)' }), 'Clipped audio')
    await user.click(screen.getByRole('button', { name: 'Reject' }))
    expect(await screen.findByText('This take was rejected, so no app is given it.')).toBeInTheDocument()
    expect(await screen.findByText(/Unclear or confusing · Clipped audio/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Reopen for review' }))
    expect(await screen.findByText('No one has decided on this take yet, so no app is given it.')).toBeInTheDocument()
  })

  it('restores a superseded take and shows action/load failures cleanly', async () => {
    const sup = openApp('/sounds/7')
    await sup.user.click(await screen.findByRole('button', { name: 'Restore this take' }))
    expect(await sup.findByText('Approved take for “cat” / “meow”.')).toBeInTheDocument()
    sup.unmount()

    server.use(soundApproveFails, soundRejectFails)
    const fail = openApp('/sounds/4')
    await fail.user.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Nothing was changed.')
    await fail.user.click(screen.getByRole('button', { name: 'Reject' }))
    await fail.user.click(screen.getByRole('button', { name: 'Reject' }))
    expect(await screen.findByText(/The sound was not rejected\./)).toBeInTheDocument()
    fail.unmount()

    const missing = openApp('/sounds/99')
    expect(await missing.findByRole('alert')).toHaveTextContent('There is no sound 99.')
    missing.unmount()

    server.use(soundError)
    openApp('/sounds/1')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
