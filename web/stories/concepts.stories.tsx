import type { Meta, StoryObj } from '@storybook/react-vite'
import { catPictures } from '../src/mocks/fixtures'
import { conceptError, conceptsEmpty, mock } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Concepts',
  render: () => <AppAt route="/concepts/1" />,
  beforeEach: () => {
    mock.pictures.push(...catPictures.map(p => ({ ...p })))
  },
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

/** Three pictures of one thing: one used by default, one tagged, one waiting. */
export const Choosing: Story = {}
export const Preferred: Story = {
  beforeEach: () => {
    mock.pictures.find(p => p.id === 101)!.preferred = true
    mock.also[1] = ['kitty']
    mock.variants[1] = ['view', ['side-view', 'front-view']]
  },
}
export const Phone: Story = { tags: ['visual-phone'] }
export const NothingMatches: Story = {
  render: () => <AppAt route="/concepts?q=zzz" />,
  beforeEach: ({ msw }) => msw.use(conceptsEmpty),
}
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(conceptError) }
