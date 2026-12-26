import type { Meta, StoryObj } from '@storybook/react-vite'
import { soundsEmpty, soundsError, soundsLoading } from '../src/mocks/sounds/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/SoundReview',
  render: () => <AppAt route="/sounds/review" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Waiting: Story = {}
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(soundsLoading) }
export const NothingWaiting: Story = { beforeEach: ({ msw }) => msw.use(...soundsEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(soundsError) }
export const Phone: Story = { tags: ['visual-phone'] }
