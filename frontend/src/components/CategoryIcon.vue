<script setup>
import { computed, ref, watch } from 'vue';
import { resolveItemIcon } from '../utils/iconResolver.js';

const props = defineProps({
  name: {
    type: String,
    default: ''
  },
  category: {
    type: String,
    default: ''
  },
  size: {
    type: [Number, String],
    default: 45
  },
  strokeWidth: {
    type: [Number, String],
    default: 2.5
  },
  color: {
    type: String,
    default: 'currentColor'
  }
});

const hasError = ref(false);

watch([() => props.name, () => props.category], () => {
  hasError.value = false;
});

const categoryClass = computed(() => {
  if (!props.category) return '';
  const lowerCat = props.category.toLowerCase();
  if (lowerCat.includes('obst & gemüse')) return 'cat-obst-gemuese';
  if (lowerCat.includes('brot & backwaren')) return 'cat-brot-backwaren';
  if (lowerCat.includes('fleisch & fisch')) return 'cat-fleisch-fisch';
  if (lowerCat.includes('milchprodukte & tiefkühlkost')) return 'cat-milch-tiefkuehl';
  if (lowerCat.includes('vorratskammer')) return 'cat-vorratskammer';
  if (lowerCat.includes('getränke & genussmittel')) return 'cat-getraenke-genuss';
  if (lowerCat.includes('drogerie, haushalt & tierbedarf')) return 'cat-drogerie-haushalt';
  return 'cat-sonstiges';
});

// Synchronous resolution to guaranteed existing SVG file
const currentImageSrc = computed(() => {
  if (hasError.value) return '';
  return resolveItemIcon(props.name, props.category);
});

const onImageError = () => {
  hasError.value = true;
};
</script>

<template>
  <div class="icon-wrapper flex items-center justify-center shrink-0">
    <!-- Initial circle fallback if icon failed to load or has no icon -->
    <div
      v-if="(!currentImageSrc || hasError) && name"
      class="fallback-initial-icon"
      :class="categoryClass"
      :style="{
        backgroundColor: color === 'currentColor' ? 'var(--ks-surface-4)' : color,
        color: 'white',
        width: !isNaN(size) ? `${size}px` : size,
        height: !isNaN(size) ? `${size}px` : size,
        borderRadius: '50%',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        fontSize: !isNaN(size) ? `${size * 0.55}px` : '1em',
        fontWeight: 'bold',
        opacity: 0.8
      }"
      :title="name"
    >
      {{ name.charAt(0).toUpperCase() }}
    </div>

    <!-- All food, paper-cut alphabet fallback & general SVGs render in their original multi-color palette -->
    <img
      v-else-if="name && currentImageSrc"
      class="item-icon-natural"
      :src="currentImageSrc"
      :style="{
        width: !isNaN(size) ? `${size}px` : size,
        height: !isNaN(size) ? `${size}px` : size
      }"
      @error="onImageError"
      alt=""
      :title="name"
      loading="eager"
      decoding="async"
      draggable="false"
    />
  </div>
</template>

<style scoped>
.item-icon-natural {
  display: inline-block;
  object-fit: contain;
  filter: drop-shadow(0 2px 5px rgba(0, 0, 0, 0.35));
  transition: transform 0.15s ease;
  user-select: none;
}
</style>
