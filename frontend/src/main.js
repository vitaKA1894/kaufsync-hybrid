import { createApp } from 'vue'
import './style.css'
import App from './App.vue'
import router from './router'
import { Capacitor } from '@capacitor/core'
import { runClient15CategoryMigration, runClientStorePresetMigration } from './utils/clientMigration'

async function purgeNativeWebViewCachesAndMount() {
  if ('serviceWorker' in navigator) {
    let hadLegacySw = Boolean(navigator.serviceWorker.controller);
    try {
      const regs = await navigator.serviceWorker.getRegistrations();
      if (regs.length > 0) {
        hadLegacySw = true;
        await Promise.all(regs.map((r) => r.unregister()));
      }
    } catch {}

    if ('caches' in window) {
      try {
        const keys = await caches.keys();
        await Promise.all(keys.map((k) => caches.delete(k)));
      } catch {}
    }

    if (hadLegacySw) {
      try {
        if (!sessionStorage.getItem('kp_sw_purged')) {
          sessionStorage.setItem('kp_sw_purged', '1');
          window.location.reload();
          return;
        }
      } catch {}
    }
  }

  runClient15CategoryMigration()
  runClientStorePresetMigration()
  const app = createApp(App)
  app.use(router)
  app.mount('#app')
}

if (Capacitor.isNativePlatform()) {
  purgeNativeWebViewCachesAndMount();
} else {
  runClient15CategoryMigration()
  runClientStorePresetMigration()
  const app = createApp(App)
  app.use(router)
  app.mount('#app')

  if ('serviceWorker' in navigator) {
    const hadController = Boolean(navigator.serviceWorker.controller);
    let refreshingFromSw = false;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (hadController && !refreshingFromSw) {
        refreshingFromSw = true;
        window.location.reload();
      }
    });

    navigator.serviceWorker.register('/sw.js').then((registration) => {
      registration.update().catch(() => {});
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') {
          registration.update().catch(() => {});
        }
      });
      console.log('ServiceWorker registration successful with scope: ', registration.scope);
    }).catch((err) => {
      console.warn('ServiceWorker registration failed: ', err);
    });
  }
}
