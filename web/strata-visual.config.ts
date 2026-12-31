// The visual suite, run by strata-react's own runner (`strata-visual`, from strata-react/visual):
// Playwright Chromium screenshots, light and dark, compared with committed baselines in
// tests/visual/baselines/ by pixelmatch. Two targets:
//
// - storybook: every story of the built Storybook (each screen in each server state);
// - app: the production build served as the Python server would (history fallback), each route at
//   a wide and a phone viewport, with every request answered in Node by the same MSW handlers the
//   jsdom tests use. Route states here are the ones a story cannot reach without a click: a removal
//   with its Undo bar, the bulk bar, a field's error. None of them writes to the mock server (the
//   removal is still inside its undo window when the shot is taken), so shots cannot affect each other.
//
// `npm run test:visual` builds both and compares; `npm run test:visual:update` writes new
// baselines. Look at a diff in tests/visual/output/ before accepting it.
import { defineVisualConfig } from 'strata-react/visual'
import { handlers } from './src/mocks/handlers'
import { decisionFails } from './src/mocks/models/handlers'
import { materialDecisionFails } from './src/mocks/materials/handlers'

// The clock is frozen: the System screen's "up 4 h" is the time since the server started, which moves every run otherwise.
export default defineVisualConfig({
  time: '2026-12-20T12:00:00Z',
  storybook: 'storybook-static',
  // Pages at once. The compare screen draws several 3D models in software on a CI runner, and with the default 4 they
  // were still drawing after the runner's 15 s wait.
  concurrency: 2,
  // The compare shots draw several 3D models at once: taken after the rest, one at a time, so they finish inside the
  // wait and the shot that ran beside them (the sounds list) can still be captured.
  alone: ['compare'],
  app: {
    dir: 'dist-visual',
    handlers,
    viewports: ['wide', 'phone'],
    routes: [
      {
        name: 'library',
        path: '/',
        states: {
          ready: [],
          waiting: { path: '/?status=candidate' },
        },
      },
      {
        name: 'browse',
        path: '/browse',
        states: {
          top: [],
          inside: { path: '/browse?node=living' },
          models: { path: '/browse?show=models&node=living' },
          materials: { path: '/browse?show=materials&node=living' },
          sounds: { path: '/browse?show=sounds&node=living' },
        },
      },
      { name: 'picture', path: '/pictures/1' },
      { name: 'picture-waiting', path: '/pictures/5' },
      { name: 'picture-parts', path: '/pictures/1/parts' },
      { name: 'review', path: '/review' },
      { name: 'materials', path: '/materials' },
      {
        name: 'material',
        path: '/materials/1',
        states: {
          ready: [],
          waiting: { path: '/materials/3' },
          failed: {
            handlers: [materialDecisionFails],
            setup: async page => {
              await page.getByRole('button', { name: 'Put back to waiting' }).click()
              await page.getByText('Nothing was changed').waitFor()
            },
          },
        },
      },
      { name: 'models', path: '/models' },
      {
        name: 'model',
        path: '/models/3',
        states: {
          ready: [],
          failed: {
            handlers: [decisionFails],
            setup: async page => {
              await page.getByRole('button', { name: 'Put back to waiting' }).click()
              await page.getByText('Nothing was changed').waitFor()
            },
          },
        },
      },
      { name: 'contested', path: '/models/compare' },
      { name: 'compare', path: '/models/compare/1' },
      { name: 'sounds', path: '/sounds' },
      { name: 'sound', path: '/sounds/1' },
      { name: 'sound-waiting', path: '/sounds/4' },
      { name: 'sound-review', path: '/sounds/review' },
      { name: 'sound-requests', path: '/sounds/requests' },
      { name: 'concepts', path: '/concepts' },
      {
        name: 'requests',
        path: '/requests',
        states: {
          ready: [],
          removed: {
            setup: async page => {
              await page.getByRole('button', { name: 'Remove unicorn' }).click()
              await page.getByRole('button', { name: 'Undo' }).waitFor()
            },
          },
          invalid: {
            setup: async page => {
              await page.getByRole('textbox', { name: 'What should it show?' }).fill('x'.repeat(121))
              await page.getByRole('button', { name: 'Ask for picture' }).click()
              await page.getByText('Use at most 120 characters').waitFor()
            },
          },
        },
      },
      { name: 'system', path: '/system' },
      { name: 'settings', path: '/settings', states: { general: [], appearance: { path: '/settings?tab=appearance' } } },
    ],
  },
})
