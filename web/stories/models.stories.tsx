import type { Meta, StoryObj } from '@storybook/react-vite'
import { modelsEmpty, modelsLong, modelsError, modelsLoading } from '../src/mocks/models/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Models',
  render: () => <AppAt route="/models" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
export const Searched: Story = { render: () => <AppAt route="/models?q=bread" /> }
export const NothingFits: Story = { render: () => <AppAt route="/models?q=apple" /> }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(modelsLoading) }
export const Empty: Story = { beforeEach: ({ msw }) => msw.use(...modelsEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(modelsError) }
/** 100 models, 48 to a page: scroll to load the next. Not screenshotted: when the next page lands depends on timing. */
export const Long: Story = { beforeEach: ({ msw }) => msw.use(...modelsLong), tags: ['no-visual'] }
export const Phone: Story = { tags: ['visual-phone'] }
