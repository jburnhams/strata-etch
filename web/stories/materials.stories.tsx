import type { Meta, StoryObj } from '@storybook/react-vite'
import { materialsEmpty, materialsError, materialsLoading } from '../src/mocks/materials/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Materials',
  render: () => <AppAt route="/materials" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const Waiting: Story = { render: () => <AppAt route="/materials?status=candidate" /> }
export const NothingFits: Story = { render: () => <AppAt route="/materials?q=marble" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(materialsLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(...materialsEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(materialsError) }
export const Phone: Story = { tags: ['visual-phone'] }
