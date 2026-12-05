import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import { VitePWA } from 'vite-plugin-pwa'

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: 'autoUpdate',
      // Our own service worker (src/sw.js) so we can handle push notifications;
      // the plugin injects the list of files to precache into it.
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.js',
      includeAssets: ['favicon-64.png', 'apple-touch-icon.png', 'logo.svg', 'logo-mark.svg'],
      manifest: {
        name: 'JAGP Diwan',
        short_name: 'Diwan',
        description: 'The official chat app of JAGP 2027',
        theme_color: '#0e0f11',
        background_color: '#0e0f11',
        display: 'standalone',
        start_url: '/',
        icons: [
          { src: 'pwa-192x192.png', sizes: '192x192', type: 'image/png' },
          { src: 'pwa-512x512.png', sizes: '512x512', type: 'image/png' },
          { src: 'maskable-512x512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
        ],
      },
      devOptions: { enabled: true, type: 'module' },
    }),
  ],
})
