import type { Meta, StoryObj } from '@storybook/react-vite'
import { soundError, soundLoading } from '../src/mocks/sounds/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Sound',
  render: () => <AppAt route="/sounds/1" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Preferred: Story = {}
export const LinkedToModel: Story = { render: () => <AppAt route="/sounds/3" /> }
export const Waiting: Story = { render: () => <AppAt route="/sounds/4" /> }
export const Rejected: Story = { render: () => <AppAt route="/sounds/6" /> }
export const Replaced: Story = { render: () => <AppAt route="/sounds/7" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(soundLoading) }
export const NoSuchSound: Story = { render: () => <AppAt route="/sounds/99" /> }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(soundError) }
export const Phone: Story = { tags: ['visual-phone'] }
