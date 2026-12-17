import { defineConfig } from 'vitest/config'
import { readFileSync } from 'node:fs'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [
    react(), tailwindcss(),
    {
      name: 'andaaz-license-notices',
      apply: 'build',
      generateBundle() {
        const packages = [
          'react', 'react-dom', 'scheduler', 'lucide-react', 'tailwindcss',
          '@fontsource-variable/newsreader', '@fontsource-variable/dm-sans',
          '@fontsource-variable/noto-sans-devanagari',
        ]
        const source = packages.map(name => {
          const path = new URL('./node_modules/' + name + '/LICENSE', import.meta.url)
          return name + '\n\n' + readFileSync(path, 'utf8')
        }).join('\n\n')
        this.emitFile({ type: 'asset', fileName: 'licenses.txt', source })
      },
    },
  ],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
  test: { include: ['src/**/*.test.ts'] },
})
