import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

// In development the browser talks only to Vite, which forwards API calls, so the
// app sees a single origin exactly as it will behind nginx in production.
const BACKEND_DEVELOPMENT_URL = 'http://localhost:8000';
const EVENTS_SERVICE_DEVELOPMENT_URL = 'http://localhost:8001';

// The event streams are served by the events service, everything else by the REST API,
// the same split nginx makes in production. A key starting with ^ is a regular expression,
// and the first key that matches wins, so the specific one must come before '/api'.
const EVENT_STREAM_PATH_PATTERN = '^/api/v1/documents/\\d+/events(?:\\?.*)?$';

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      [EVENT_STREAM_PATH_PATTERN]: EVENTS_SERVICE_DEVELOPMENT_URL,
      '/api': BACKEND_DEVELOPMENT_URL,
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/testSetup.ts'],
  },
});
