<script setup lang="ts">
import { ref } from 'vue'
import { avatarStyle, type Frame } from './game'
import { Gem } from 'lucide-vue-next'

defineProps<{ photo?: string|null; avatar?: number; frame?: Frame; diamonds?: number }>()
const failed = ref('')
</script>

<template>
  <span class="avatar" :style="avatarStyle(avatar ?? 0)">
    <img class="photo" v-if="photo && failed!==photo" :key="photo" :src="photo" alt=""
      @error="failed=($event.target as HTMLImageElement).getAttribute('src') ?? ''"/>
    <img v-if="frame && frame!=='base'" class="frame" :data-frame="frame"
      :src="'/frame-'+frame+'.webp'" alt="" draggable="false"/>
    <span v-if="diamonds" class="diamond-count" :title="'可用钻石 × ' + diamonds" :aria-label="diamonds + ' 颗钻石'">
      <Gem :size="12" aria-hidden="true"/>{{diamonds}}
    </span>
  </span>
</template>

<style scoped>
.avatar{position:relative}
.avatar:has(.photo){background-image:none}
.photo{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:inherit}
.frame{position:absolute;pointer-events:none;max-width:none;width:118%;left:50%;top:50%;transform:translate(-50%,-50%)}
.frame[data-frame=medium]{top:53%}
.frame[data-frame=high]{width:137%;top:47%}
.frame[data-frame=gilt]{width:138%}
.diamond-count {
  position:absolute;bottom:-4px;right:-4px;z-index:1;display:flex;align-items:center;gap:2px;
  padding:1px 4px 1px 2px;border:1px solid #7ce5ff;border-radius:10px;color:#f1fcff;
  background:linear-gradient(#174e79,#082440);box-shadow:0 1px 3px #00152d99;
  font:700 11px/1.15 system-ui;font-variant-numeric:tabular-nums;white-space:nowrap;
}
.diamond-count svg{color:#acf7ff;fill:#1889cf;flex:none}
</style>
