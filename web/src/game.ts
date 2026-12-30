import { computed, ref, shallowRef } from 'vue'

export type Frame = 'base' | 'low' | 'medium' | 'high'
export interface Player {
  frame?: Frame
  id: number; name: string; avatar: number; stack: number; score: number; diamonds?: number
  hands: number; wins: number; average?: number|null; rate: number; bot: boolean; member: boolean; photo: string|null
}
export interface ChatLine { id: number; photo: string|null; text: string; name: string; time: number }
export type Tier = 'low' | 'medium' | 'high' | 'special'
export type Gift = 'flower' | 'tomato' | 'egg' | 'tip'
export const stickers = {beg:'求打赏', allin:'来梭哈', mercy:'放过我', shock:'这能输'} as const
export type Sticker = keyof typeof stickers
export interface Reaction { sender: number; target: number; item: Gift|Sticker; readyAt: number; amount?:number }
export interface Seat extends Player {
  available: number; handLimit: number; streak: number; canReceiveTip: boolean
  active: boolean; offline: boolean; away: boolean; leaving: boolean; cards?: string[]; bet?: number
  folded?: boolean; dealer?: boolean; action?: string; delta?: number; rank?: string; best?: string[]
  tier?: Tier | null
}
export interface Round {
  hand: number; board: string[]; mine: string[]; log: string[]; delta: number; date: string
  results: {id: number; name: string; cards: string[]; rank: string; delta: number}[]
}
export interface EventRow { id: number; text: string; kind: string; time: number }
export interface Snapshot {
  ownedFrames?: Frame[]
  framePrices?: Record<Exclude<Frame, 'base'>, number>
  weeklyDue?: number; settling?: boolean; settlementVersion?: number
  handCap: number; refillAmount: number; turnSeconds: number
  me: Player; seats: (Seat|null)[]; queue: number; version: number; hand: number
  watchOnly: boolean; paused: boolean; canRefill: boolean
  refillsLeft: number|null
  tipLimit: number; tipBusy: boolean; tip: {target:number;token:string;expires:number}|null
  actor: number|null; phase: 'idle'|'play'|'starting'|'result'; street: string
  legal: null|{call: number; min: number|null; max: number|null; matched: number; fold: boolean}
  board: string[]; pot: number; events: EventRow[]; blinds: number[]; deadline: number; now: number
  awards: {id: number; pool: number; amount: number}[]; reactionReadyAt: number
}
export const table = shallowRef<Snapshot>()
export const ownQQ = ref('')
export const mine = computed(() => table.value?.seats.find(p => p?.id === table.value?.me.id))
export const people = computed(() => table.value?.seats.filter((p): p is Seat => !!p) || [])
export const ranking = shallowRef<Player[]>([])
export const rounds = shallowRef<Round[]>([])
export const chat = shallowRef<ChatLine[]>([])
export const listening = ref(false)
export const status = ref<'entry'|'connecting'|'online'|'taken'|'offline'|'removed'>('connecting')
export const loginError = ref('')
export const toast = ref('')
export const now = ref(Date.now()/1000)
export const reaction = shallowRef<Reaction>()
const reactionReadyAt = ref(0)
export const cooldown = computed(()=>reactionReadyAt.value > now.value ? 1 : 0)
export const remaining = computed(() => Math.max(0, (table.value?.deadline || 0) - now.value))
export const seconds = computed(() => Math.ceil(remaining.value))
export const fmt = (v: number) => v.toLocaleString('en-US')
export function averageScore(v?: number|null) {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '—'
  return (v > 0 ? '+' : '') + v.toFixed(2)
}
export const signed = (v: number) => (v > 0 ? '+' : '') + fmt(v)
export const avatarStyle = (i: number) => ({ backgroundPosition: `${i%3*50}% ${Math.floor(i/3)*50}%` })
export const sound = ref(localStorage.getItem('qqpoker.sound') !== 'off')
export const motion = ref(localStorage.getItem('qqpoker.motion') !== 'off'
  && !matchMedia('(prefers-reduced-motion: reduce)').matches)
export const remote = !['127.0.0.1','localhost'].includes(location.hostname)
export const independent = !remote && new URLSearchParams(location.search).has('guest')
export async function invitation() {
  if (remote) return location.origin + location.pathname
  try {
    const res = await fetch('/api/invite', {cache:'no-store'})
    return (await res.json()).url as string || ''
  } catch { return '' }
}
const session = independent ? sessionStorage : localStorage
const key = independent ? 'qqpoker.guest' : 'qqpoker.identity'
const guestKey = key+'.local'
let ws: WebSocket|undefined, timer = 0, retry = 0, offset = 0
let context: AudioContext | undefined

// Short procedural effects, only after the first user gesture.
function unlock() {
  if (!sound.value || !window.AudioContext) return
  context ??= new AudioContext()
  if (context.state === 'suspended') void context.resume()
}
window.addEventListener('pointerdown', unlock)
export function effect(type: 'bet'|'turn'|'deal'|'win') {
  const audio = context
  if (!audio || !sound.value || document.hidden) return
  const tones = {bet:[1250,950], turn:[665], deal:[180,250], win:[880,1300,1610]}[type]
  tones.forEach((freq, i) => {
    const t = audio.currentTime + i*(type === 'win' ? .075 : .028)
    const duration = type === 'turn' || type === 'win' ? .26 : .055
    const vol = audio.createGain()
    const osc = audio.createOscillator()
    osc.type = type === 'deal' ? 'triangle' : 'sine'
    osc.frequency.value = freq
    vol.gain.setValueAtTime(.0001, t)
    vol.gain.exponentialRampToValueAtTime(.043, t+.004)
    vol.gain.exponentialRampToValueAtTime(.0001, t+duration)
    osc.connect(vol).connect(audio.destination)
    osc.start(t)
    osc.stop(t+duration+.02)
  })
}
export function notify(text: string) {
  toast.value = text
  clearTimeout(timer)
  timer = window.setTimeout(() => toast.value = '', 2500)
}
export function send(type: string, data: object = {}) {
  if (ws?.readyState !== 1) { notify('正在连接牌桌…'); return }
  ws.send(JSON.stringify({type, ...data}))
}
function clearTable() {
  table.value = undefined
  ownQQ.value = ''
  rounds.value = []
  ranking.value = []
  chat.value = []
  reaction.value = undefined
  reactionReadyAt.value = 0
  listening.value = false
}
export function changeAccount() {
  if (mine.value?.active && status.value==='online') return notify('请先在设置中选择本手后离座')
  if (status.value==='online') send('leave')
  clearTimeout(retry)
  ws?.close()
  ws = undefined
  session.removeItem(key)
  clearTable()
  loginError.value = ''
  status.value = 'entry'
}
export function guest() {
  connect({token:session.getItem(guestKey)})
}
export function rejoin() {
  connect({token:session.getItem(key)})
}
export function connect(identity?:{qq?:string;token?:string|null}) {
  clearTimeout(retry)
  const hello = identity ?? {token:session.getItem(key)}
  if (!identity && !hello.token && !independent) {
    status.value = 'entry'
    return
  }
  loginError.value = ''
  status.value = 'connecting'
  let retryGroup = false
  const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`)
  ws = socket
  socket.onopen = () => {
    if (socket === ws) send('hello', {...hello, manual:!!identity})
  }
  socket.onmessage = e => {
    if (socket !== ws) return
    const msg = JSON.parse(e.data)
    if (msg.type === 'loginError') {
      if (msg.retryable && hello.token && table.value?.me.member) {
        retryGroup = true
        return
      }
      if (hello.token && hello.token === session.getItem(guestKey)) session.removeItem(guestKey)
      loginError.value = msg.message
      clearTable()
      status.value = 'entry'
    }
    if (msg.type === 'welcome') {
      session.setItem(key, msg.token)
      ownQQ.value = msg.qq || ''
      if (!msg.member) session.setItem(guestKey, msg.token)
      chat.value = []
      listening.value = false
    }
    if (msg.type === 'table') {
      status.value = 'online'
      offset = msg.now - Date.now()/1000
      now.value = msg.now
      reactionReadyAt.value = msg.reactionReadyAt || 0
      table.value = msg
      if (!msg.me.member || msg.phase==='idle' || msg.phase==='starting') {
        chat.value = []
        listening.value = false
      }
    }
    if (msg.type === 'chatStatus') listening.value = msg.live
    if (msg.type === 'chat') chat.value = [...chat.value,...msg.items].slice(-30)
    if (msg.type === 'reaction') {
      if (msg.sender === table.value?.me.id) reactionReadyAt.value = msg.readyAt
      reaction.value = msg
    }
    if (msg.type === 'ranking') ranking.value = msg.items
    if (msg.type === 'history') rounds.value = msg.items
    if (msg.type === 'error') notify(msg.message)
  }
  socket.onclose = e => {
    if (socket !== ws || status.value==='entry') return
    if (e.code === 4002 || e.code === 4004) {
      clearTable()
      loginError.value = e.code === 4004 ? '你已被移出房间，本手正在托管，请等结算后重新入桌' : '你已被移出房间'
      status.value = 'removed'
    } else if (e.code === 4001) {
      clearTable()
      status.value = 'taken'
    } else if (identity && !table.value) {
      loginError.value = '暂时无法连接牌桌，请重试'
      status.value = 'entry'
    } else {
      status.value = 'offline'
      retry = window.setTimeout(()=>connect(), retryGroup ? 5000 : 1500)
    }
  }
}
setInterval(() => now.value = Date.now()/1000 + offset, 150)
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && status.value === 'online') send('sync')
})
