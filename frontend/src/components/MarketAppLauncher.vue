<script setup>
defineProps({
  visible: {
    type: Boolean,
    default: false
  },
  apps: {
    type: Array,
    default: () => []
  },
  subtitle: {
    type: String,
    default: 'Coupons & Bonus öffnen'
  },
  launchingPackageId: {
    type: String,
    default: ''
  }
});

const emit = defineEmits(['launch']);
</script>

<template>
  <div v-if="visible && apps && apps.length > 0" class="ks-market-launcher-block">
    <button
      v-for="app in apps"
      :key="app.packageId"
      type="button"
      class="ks-market-launcher-btn"
      :class="{ 'is-partner': app.isPartner, 'is-launching': launchingPackageId === app.packageId }"
      :disabled="Boolean(launchingPackageId)"
      @click="emit('launch', app)"
    >
      <span class="ks-launcher-leading-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor">
          <path d="M19 19H5V5h7V3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14c1.1 0 2-.9 2-2v-7h-2v7zM14 3v2h3.59l-9.83 9.83 1.41 1.41L19 6.41V10h2V3h-7z"/>
        </svg>
      </span>
      <span class="ks-launcher-text-col">
        <span class="ks-launcher-title">{{ app.label }} öffnen</span>
        <span class="ks-launcher-sub">{{ subtitle }}</span>
      </span>
      <span class="ks-launcher-trailing" aria-hidden="true">
        <span v-if="launchingPackageId === app.packageId" class="ks-launcher-spinner"></span>
        <svg v-else viewBox="0 0 24 24" width="18" height="18" fill="currentColor">
          <path d="M10 6 8.59 7.41 13.17 12l-4.58 4.59L10 18l6-6z"/>
        </svg>
      </span>
    </button>
  </div>
</template>

<style scoped>
.ks-market-launcher-block {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
  text-align: left;
}

.ks-market-launcher-btn {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  min-height: 52px;
  padding: 10px 14px;
  border-radius: 14px;
  background: #131b2e;
  border: 1px solid rgba(56, 189, 248, 0.24);
  color: #f8fafc;
  cursor: pointer;
  text-align: left;
  transition: border-color 0.15s ease, transform 0.1s ease, background-color 0.15s ease;
}

.ks-market-launcher-btn.is-partner {
  border-color: rgba(96, 165, 250, 0.28);
}

.ks-market-launcher-btn:active:not(:disabled) {
  transform: scale(0.985);
}

.ks-market-launcher-btn:disabled {
  opacity: 0.7;
  cursor: wait;
}

.ks-launcher-leading-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: rgba(56, 189, 248, 0.14);
  color: #38bdf8;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.ks-market-launcher-btn.is-partner .ks-launcher-leading-icon {
  background: rgba(0, 85, 165, 0.36);
  color: #93c5fd;
}

.ks-launcher-text-col {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.ks-launcher-title {
  font-size: 14px;
  font-weight: 700;
  color: #f8fafc;
  line-height: 1.25;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ks-launcher-sub {
  font-size: 12px;
  font-weight: 500;
  color: #94a3b8;
  line-height: 1.25;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.ks-launcher-trailing {
  color: #94a3b8;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.ks-launcher-spinner {
  width: 16px;
  height: 16px;
  border: 2px solid rgba(56, 189, 248, 0.3);
  border-top-color: #38bdf8;
  border-radius: 50%;
  animation: ksLauncherSpin 0.8s linear infinite;
  display: inline-block;
}

@keyframes ksLauncherSpin {
  to { transform: rotate(360deg); }
}
</style>
