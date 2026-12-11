import { defineConfig } from '@umijs/max';
import routes from './routes';
import proxy from './proxy';

export default defineConfig({
  hash: true,
  antd: {},
  access: {},
  model: {},
  initialState: {},
  request: {},
  layout: {
    title: 'JUMOON',
  },
  // Browser tab icon only (sidebar/login logos unchanged)
  favicons: ['/favicon.png'],
  routes,
  proxy,
  mock: false,
  npmClient: 'pnpm',
});
