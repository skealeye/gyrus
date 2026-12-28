import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  base: './',
  plugins: [react()],
  build: {
    rolldownOptions: {
      output: {
        // The libraries get their own chunks, apart from the app's code: no chunk is near the 500 kB warning, and the
        // overlays (src/overlays.ts) and the search addon are separate chunks that load on demand.
        codeSplitting: {
          groups: [
            { name: 'xterm', test: /node_modules[\\/]@xterm[\\/](xterm|addon-fit|addon-webgl)[\\/]/ },
            { name: 'react', test: /node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
          ],
        },
      },
    },
  },
  // Keep CSS so tests can read stylesheets with `?raw` (vitest empties CSS modules by default).
  test: { css: true },
})
