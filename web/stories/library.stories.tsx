import type { Meta, StoryObj } from '@storybook/react-vite'
import { facetsError, picturesEmpty, picturesError, picturesLaterPageError, picturesLoading, picturesLong } from '../src/mocks/handlers'
import { AppAt } from './app-at'

const meta = {
  title: 'Screens/Library',
  render: () => <AppAt route="/" />,
  tags: ['visual-wide'],
} satisfies Meta
export default meta
type Story = StoryObj<typeof meta>

export const Ready: Story = {}
/** Only the pictures waiting for approval, as a link opens them. */
export const WaitingForApproval: Story = { render: () => <AppAt route="/?status=candidate" /> }
export const Searched: Story = { render: () => <AppAt route="/?q=ele" /> }
/** 130 pictures, 48 to a page: scroll the grid to load the next. Not screenshotted: when the next page lands depends on timing. */
export const Long: Story = { beforeEach: ({ msw }) => msw.use(...picturesLong), tags: ['no-visual'] }
export const Loading: Story = { beforeEach: ({ msw }) => msw.use(picturesLoading) }
export const NothingFits: Story = { beforeEach: ({ msw }) => msw.use(picturesEmpty) }
export const ServerError: Story = { beforeEach: ({ msw }) => msw.use(picturesError, facetsError) }
/** The first page arrives and every later one fails: press Show more pictures to see the Try again row. */
export const LaterPageFails: Story = { beforeEach: ({ msw }) => msw.use(picturesLaterPageError), tags: ['no-visual'] }
export const Phone: Story = { tags: ['visual-phone'] }
