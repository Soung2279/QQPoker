<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { ArrowRight, Copy, UsersRound } from 'lucide-vue-next'
import { connect, guest, invitation, loginError, notify, remote } from './game'
import Splash from './Splash.vue'

const qq = ref('')
const ready = ref<boolean>()
const group = ref('1006090183')
const link = ref('')
let refresh = 0
async function updateLink() { link.value = await invitation() }
async function copyLink() {
  await updateLink()
  if (!link.value) return notify('正在更新好友链接，请稍后重试')
  try {
    await navigator.clipboard.writeText(link.value)
    notify('已复制好友邀请链接')
  } catch { window.prompt('请复制完整的好友邀请链接',link.value) }
}
onMounted(async () => {
  if (!remote) {
    void updateLink()
    refresh = window.setInterval(updateLink, 10000)
  }
  try {
    const response = await fetch('/api/status', {cache:'no-store'})
    const info = await response.json()
    group.value = String(info.group)
    ready.value = info.astrbot
  } catch { ready.value = false }
})
onUnmounted(() => clearInterval(refresh))
function enter(){
  const number = qq.value.trim()
  if (!/^[1-9][0-9]{4,11}$/.test(number)) {
    loginError.value = '请输入正确的 QQ 号'
    return
  }
  connect({qq:number})
}
</script>

<template>
  <div class="entrance">
    <form class="entry-panel" @submit.prevent="enter">
      <Splash/>
      <h1 class="brand"><strong>QQ<span>Poker</span></strong></h1>
      <div class="group"><UsersRound :size="16"/> QQ 群 {{group}}</div>
      <label for="qq">你的 QQ 号</label>
      <input id="qq" type="text" inputmode="numeric" v-model="qq" maxlength="12"
        placeholder="请输入群内的 QQ 号" autocomplete="off" @input="loginError=''"/>
      <p v-if="loginError" role="alert" class="error">{{loginError}}</p>
      <p v-else-if="ready===false" class="error">群连接暂不可用，请稍后重试</p>
      <p v-else>入桌时同步群名片、头像和个人战绩</p>
      <button type="submit" class="primary wide">加入牌桌 <ArrowRight :size="19"/></button>
      <button v-if="!remote" type="button" class="guest" @click="guest">以游客身份入桌</button>
      <button v-if="link" type="button" class="guest invite" @click="copyLink"><Copy :size="15"/>复制好友邀请链接</button>
    </form>
  </div>
</template>

<style scoped>
.entrance{position:absolute;inset:0;overflow:auto;display:grid;place-items:center;padding:26px 16px;
  background:linear-gradient(180deg,#06193318,#0212255e)}
.entry-panel{position:relative;width:min(390px,100%);text-align:center;padding:0 34px 23px;
  margin-top:54px;border:1px solid #b8e0f151;border-radius:26px;
  background:linear-gradient(150deg,#174354ee,#0b273ff5 45%,#0a1a31f5);
  box-shadow:0 25px 90px #020b1ca3,inset 0 2px 1px #ffffff15;animation:appear .25s ease-out}
.entry-panel .splash{font-size:min(.93px,.13vh,.25vw);margin:-64px auto 6px}
.brand{justify-content:center;margin-bottom:12px}
.brand strong{font-size:40px;letter-spacing:-2px}
.group,.guest{display:flex;align-items:center;justify-content:center;gap:8px;color:#c5ddeb;font-size:14px}
.group svg{color:#83dccb}
label{display:block;margin:26px 0 8px;text-align:left;color:#deedf9;font-size:14px;font-weight:600}
.entry-panel input{width:100%;padding:12px 14px;font-size:16px;border-radius:11px}
input::placeholder{color:#8196ae}
.entry-panel p{color:#a5bdd1;font-size:13px;text-align:left;margin:9px 0 14px}
.entry-panel p.error{color:#ffbc99}
.guest{width:100%;margin-top:13px;min-height:34px}
.guest.invite{border-top:1px solid #b8e0f129;color:#91e8ce;padding-top:12px;margin-top:8px}
@media(max-width:400px){.entry-panel{padding:0 22px 15px}.entry-panel .splash{margin-top:-49px}}
</style>
