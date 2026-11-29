<script setup>
import { computed } from 'vue';
import { UI_ICONS } from '../utils/uiIcons.js';

const props = defineProps({
  name: {
    type: String,
    required: true
  },
  size: {
    type: [Number, String],
    default: 18
  },
  color: {
    type: String,
    default: 'currentColor'
  }
});

const svgMarkup = computed(() => {
  const key = props.name.replace(/\.svg$/i, '');
  return UI_ICONS[key] || '';
});

const iconStyle = computed(() => {
  const dim = typeof props.size === 'number' || !Number.isNaN(Number(props.size))
    ? `${props.size}px`
    : props.size;
  return {
    width: dim,
    height: dim,
    color: props.color
  };
});
</script>

<template>
  <span
    class="ui-svg-icon"
    :style="iconStyle"
    aria-hidden="true"
    v-html="svgMarkup"
  />
</template>

<style scoped>
.ui-svg-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  line-height: 0;
}

.ui-svg-icon :deep(svg) {
  width: 100%;
  height: 100%;
  display: block;
}
</style>
