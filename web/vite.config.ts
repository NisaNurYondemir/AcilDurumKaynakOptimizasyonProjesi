import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

// GitHub Pages alt yolu için: BASE_PATH=/RepoAdi/ npm run build
const base = process.env.BASE_PATH ?? '/'

export default defineConfig({
  base,
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['favicon.svg', 'apple-touch-icon.png'],
      manifest: {
        name: 'Acil Dispatch',
        short_name: 'Acil Dispatch',
        description: 'Ambulans, itfaiye ve polis atama politikalarını harita üzerinde simüle et ve karşılaştır',
        lang: 'tr',
        theme_color: '#ec4647',
        background_color: '#f7f6f3',
        display: 'standalone',
        start_url: '.',
        icons: [
          { src: 'pwa-192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512.png', sizes: '512x512', type: 'image/png' },
          { src: 'pwa-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
      workbox: {
        // Python motoru (Pyodide çekirdeği + uygulama zip'i) de önbelleğe alınır:
        // site bir kez açıldıktan sonra çevrimdışı da çalışır.
        globPatterns: ['**/*.{js,mjs,css,html,svg,png,wasm,zip,json}'],
        globIgnores: ['**/pyodide/pyodide-lock.json'],
        maximumFileSizeToCacheInBytes: 16 * 1024 * 1024,
        runtimeCaching: [
          {
            // Statik demo verisi: çevrimdışı da açılsın.
            urlPattern: ({ url }) => url.pathname.includes('/data/'),
            handler: 'StaleWhileRevalidate',
            options: { cacheName: 'demo-data', expiration: { maxEntries: 200 } },
          },
        ],
      },
    }),
  ],
  worker: { format: 'es' },
  server: {
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
