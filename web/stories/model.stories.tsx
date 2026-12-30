import type { Meta, StoryObj } from '@storybook/react-vite'
import { decisionFails, glbGone, modelError, modelLoading, ofAProduct } from '../src/mocks/models/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Model',
  render: () => <AppAt route="/models/3" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Approved: Story = {}
/** Approved, but the name gets another one. */
export const NotTheOneGiven: Story = { render: () => <AppAt route="/models/5" /> }
export const Waiting: Story = { render: () => <AppAt route="/models/6" /> }
export const Rejected: Story = { render: () => <AppAt route="/models/7" /> }
export const Replaced: Story = { render: () => <AppAt route="/models/8" /> }
export const FileGone: Story = { beforeEach: ({ msw }) => msw.use(glbGone) }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(modelLoading) }
export const NoSuchModel: Story = { render: () => <AppAt route="/models/99" /> }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(modelError) }
/** Made from a real product, with what its shop says of it. */
export const OfAProduct: Story = { beforeEach: ({ msw }) => msw.use(ofAProduct) }
/** Press Put back to waiting to see it. */
export const DecisionFails: Story = { beforeEach: ({ msw }) => msw.use(decisionFails), tags: ['no-visual'] }
export const Phone: Story = { tags: ['visual-phone'] }
