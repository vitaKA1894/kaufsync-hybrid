<script setup>
import { computed } from 'vue';
import { getStoreMonogramMeta } from '../utils/storeMonogram';

const props = defineProps({
  name: {
    type: String,
    default: ''
  },
  size: {
    type: [Number, String],
    default: 36
  }
});

const meta = computed(() => getStoreMonogramMeta(props.name));

const numSize = computed(() => {
  const n = Number(props.size);
  return Number.isFinite(n) && n > 0 ? n : 36;
});

const boxStyle = computed(() => {
  const px = `${numSize.value}px`;
  const radius = Math.max(6, Math.round(numSize.value * 0.27));
  const fontSize = meta.value.letters.length > 1
    ? Math.max(10, Math.round(numSize.value * 0.39))
    : Math.max(11, Math.round(numSize.value * 0.48));
  return {
    width: px,
    height: px,
    borderRadius: `${radius}px`,
    background: meta.value.bg,
    border: `1px solid ${meta.value.accent}4D`,
    color: meta.value.fg,
    fontSize: `${fontSize}px`
  };
});
</script>

<template>
  <div class="store-monogram-badge" :style="boxStyle" :title="name">
    <span>{{ meta.letters }}</span>
  </div>
</template>

<style scoped>
.store-monogram-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-weight: 800;
  letter-spacing: -0.02em;
  line-height: 1;
  user-select: none;
  box-sizing: border-box;
}
</style>
