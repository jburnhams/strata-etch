import { describe, expect, it } from 'vite-plus/test'
import { approveFails, pictureError } from '../../src/mocks/handlers'
import { openApp, screen } from '../utils/render'
import { mock, server } from '../utils/server'

describe('Picture', () => {
  it('shows the picture, where it came from and the decision as it stands', async () => {
    openApp('/pictures/1')
    expect(await screen.findByRole('heading', { level: 1, name: 'cat' })).toBeInTheDocument()
    expect(screen.getByRole('img', { name: 'cat' })).toHaveAttribute('src', expect.stringContaining('/api/pictures/1/png?size=512'))
    expect(screen.getByText('Approved: imported with the library, no decision made here yet.')).toBeInTheDocument()
    expect(screen.getByText('Apache-2.0')).toBeInTheDocument()
    expect(screen.getByText('Noto colour emoji', { selector: 'dd *, dd' })).toBeInTheDocument()
  })

  it('unapproves an approved picture, and the library follows', async () => {
    const { user } = openApp('/pictures/1')
    await user.click(await screen.findByRole('button', { name: 'Unapprove' }))
    expect(await screen.findByText('Unapproved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.pictures[0].status).toBe('candidate')
  })

  it('approves a picture that waits, and says when', async () => {
    const { user } = openApp('/pictures/5')
    expect(await screen.findByText(/^Not approved: imported/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('Approved', { selector: '[role=status]' })).toBeInTheDocument()
    expect(mock.pictures[4].status).toBe('approved')
  })

  it('says what happened when the decision does not go through', async () => {
    server.use(approveFails)
    const { user } = openApp('/pictures/5')
    await user.click(await screen.findByRole('button', { name: 'Approve' }))
    expect(await screen.findByText('The server could not answer (503). The decision was not saved.')).toBeInTheDocument()
  })

  it('says so when there is no such picture', async () => {
    openApp('/pictures/99')
    expect(await screen.findByRole('alert')).toHaveTextContent('There is no picture 99.')
  })

  it('says the server could not answer', async () => {
    server.use(pictureError)
    openApp('/pictures/1')
    expect(await screen.findByRole('alert')).toHaveTextContent('The server could not answer (503)')
  })
})
