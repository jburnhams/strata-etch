import type { Meta, StoryObj } from '@storybook/react-vite'
import { soundRequestsEmpty, soundRequestsError, soundRequestsLoading } from '../src/mocks/sounds/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/SoundRequests',
  render: () => <AppAt route="/sounds/requests" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(soundRequestsLoading) }
export const Nothing: Story = { beforeEach: ({ msw }) => msw.use(soundRequestsEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(soundRequestsError) }
export const Phone: Story = { tags: ['visual-phone'] }
