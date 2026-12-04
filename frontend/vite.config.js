import { defineConfig } from 'vite';
import vue from '@vitejs/plugin-vue';
import { VitePWA } from 'vite-plugin-pwa';

export default defineConfig({
  build: {
    cssTarget: ['chrome100', 'safari15', 'ios15']
  },
  optimizeDeps: {
    exclude: ['@undecaf/zbar-wasm']
  },
  plugins: [

    vue(),
    VitePWA({
      strategies: 'injectManifest',
      srcDir: 'src',
      filename: 'sw.js',
      registerType: 'autoUpdate',
      injectManifest: {
        globPatterns: ['**/*.{js,css,html,png,svg,wasm}'],
        maximumFileSizeToCacheInBytes: 5 * 1024 * 1024
      },
      includeAssets: [
        'favicon.ico',
        'favicon-16x16.png',
        'favicon-32x32.png',
        'apple-touch-icon-180.png',
        'kaufsync-logo.png',
        'kaufsync-icon-any-192.png',
        'kaufsync-icon-any-512.png',
        'kaufsync-icon-maskable-192.png',
        'kaufsync-icon-maskable-512.png',
        'kaufsync-badge-96.png'
      ],
      manifest: {
        name: 'Kaufpilot',
        short_name: 'Kaufpilot',
        title: 'Kaufpilot',
        theme_color: '#0a0f1a',
        background_color: '#0a0f1a',
        display: 'standalone',
        orientation: 'portrait',
        shortcuts: [
          {
            name: 'Artikel hinzufügen',
            short_name: 'Hinzufügen',
            description: 'Direkt einen Artikel zur zuletzt geöffneten Liste hinzufügen',
            url: '/?shortcut=add',
            icons: [{ src: '/kaufsync-icon-any-192.png', sizes: '192x192', type: 'image/png' }]
          },
          {
            name: 'Barcode scannen',
            short_name: 'Scannen',
            description: 'Direkt den Barcode-Scanner öffnen',
            url: '/?shortcut=scan',
            icons: [{ src: '/kaufsync-icon-any-192.png', sizes: '192x192', type: 'image/png' }]
          },
          {
            name: 'Rezept importieren',
            short_name: 'Rezept',
            description: 'Zutaten per Link oder Text importieren',
            url: '/?shortcut=recipe',
            icons: [{ src: '/kaufsync-icon-any-192.png', sizes: '192x192', type: 'image/png' }]
          }
        ],
        share_target: {
          action: '/share-target',
          method: 'GET',
          params: {
            title: 'title',
            text: 'text',
            url: 'url'
          }
        },
        icons: [
          {
            src: '/kaufsync-icon-any-192.png',
            sizes: '192x192',
            type: 'image/png',
            purpose: 'any'
          },
          {
            src: '/kaufsync-icon-any-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'any'
          },
          {
            src: '/kaufsync-icon-maskable-192.png',
            sizes: '192x192',
            type: 'image/png',
            purpose: 'maskable'
          },
          {
            src: '/kaufsync-icon-maskable-512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable'
          }
        ]
      }
    })
  ],
  server: {
    host: true,
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://127.0.0.1:8000',
        ws: true,
      }
    }
  }
});