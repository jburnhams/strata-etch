import type { Meta, StoryObj } from '@storybook/react-vite'
import { picturesEmpty, picturesError, picturesLoading } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Review',
  render: () => <AppAt route="/review" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

/** The oldest waiting picture: Approve is the filled button. */
export const Waiting: Story = {}
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(picturesLoading) }
export const NothingWaiting: Story = { beforeEach: ({ msw }) => msw.use(picturesEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(picturesError) }
export const Phone: Story = { tags: ['visual-phone'] }
