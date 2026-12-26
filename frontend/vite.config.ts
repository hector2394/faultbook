import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const project = readFileSync(new URL('../pyproject.toml', import.meta.url), 'utf8')
const version = /^version = "(.+)"$/m.exec(project)?.[1]
if (!version) throw new Error('Missing version in pyproject.toml')

export default defineConfig({
  base: './',
  define: { __VERSION__: JSON.stringify(version) },
  build: {
    manifest: 'manifest.json',
    license: { fileName: 'licenses.md' },
    rollupOptions: {
      output: { manualChunks: { react: ['react', 'react-dom/client', 'react/jsx-runtime'] } },
    },
  },
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  test: { include: ['tests/**/*.test.{ts,tsx}'], allowOnly: false },
})
