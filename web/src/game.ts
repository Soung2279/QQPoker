import { computed, ref, shallowRef } from 'vue'

export type Frame = 'base' | 'low' | 'medium' | 'high' | 'gilt'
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
export interface Reaction {
  sender: number; target: number; item: Gift|Sticker; readyAt: number; otherReadyAt?: number
  amount?: number; reward?: number
}
export interface Seat extends Player {
  available: number; handLimit: number; streak: number; canReceiveTip: boolean
  active: boolean; offline: boolean; away: boolean; leaving: boolean; cards?: string[]; bet?: number
  folded?: boolean; dealer?: boolean; action?: string; delta?: number; rank?: string; best?: string[]
  tier?: Tier | null; bonus?: number; dualReward?: number
  redraw?: 'pending'|'kept'|'used'; hexIndex?: number
  refund?: {version:number; amount:number}
}
export interface HexSummary {
  id: string; title: string; description: string
}
export interface Hex extends HexSummary {
  id: 'basic'|'refresh'|'prism'|'mage'|'lone'|'blade'|'wealth'|'glass'|'science'|'upgrade'|'snow'|'giant'
    | 'stand'|'fate'|'numbers'|'faces'|'duality'
    | 'ace'|'two'|'king' // Historical hands and older servers only.
  details?: string[]
  upgradeRank?: string
  flopIndex?: number; flopCard?: string; remaining?: number
  snowReward?: number; snowThrowsLeft?: number
  lonePercent?: number; standBonus?: number
  fate?: {total:number; target:number|null; level:number; done:boolean; max?:number}
}
export interface Round {
  hand: number; board: string[]; mine: string[]; log: string[]; delta: number; date: string
  hex?: Pick<Hex,'id'|'title'|'upgradeRank'>
  results: {
    id: number; name: string; cards: string[]; rank: string; delta: number
    bonus?: number; refund?: number; covered?: number; snowReward?: number; dualReward?: number; fatePaid?: number
  }[]
}
export interface EventRow { id: number; text: string; kind: string; time: number }
export interface HexVote {
  id: string; target: boolean; solo: boolean; voters: {id:number; agree:boolean|null}[]
  round?: number
  outcome: 'passed'|'rejected'|'tie'|'timeout'|null
}
export interface Snapshot {
  ownedFrames?: Frame[]
  framePrices?: Partial<Record<Exclude<Frame, 'base'>, number>>
  weeklyDue?: number; settling?: boolean; settlementVersion?: number
  handCap: number; refillAmount: number; turnSeconds: number
  me: Player; seats: (Seat|null)[]; queue: number; version: number; hand: number
  watchOnly: boolean; paused: boolean; canRefill: boolean
  refillsLeft: number|null
  tipLimit: number; tipBusy: boolean; tip: {target:number;token:string;expires:number}|null
  actor: number|null; phase: 'idle'|'play'|'starting'|'voting'|'reveal'|'intro'|'opening'|'result'; street: string
  hexVote: HexVote|null; hexActive: boolean; hex: Hex|null
  hexCycle?: {normalHands:number; remaining:number}|null
  hexVotePending: boolean; canRequestHexVote: boolean
  legal: null|{call: number; min: number|null; max: number|null; matched: number; fold: boolean}
  board: string[]; pot: number; events: EventRow[]; blinds: number[]; deadline: number; now: number
  awards: {id: number; pool: number; amount: number}[]; reactionReadyAt: number; reactionOtherReadyAt?: number
}
export const table = shallowRef<Snapshot>()
export const hexCatalog = shallowRef<HexSummary[]>()
export const ownQQ = ref('')
export const mine = computed(() => table.value?.seats.find(p => p?.id === table.value?.me.id))
export const people = computed(() => table.value?.seats.filter((p): p is Seat => !!p) || [])
export const ranking = shallowRef<Player[]>([])
export const tipRanking = shallowRef<(Player & {sent:number; times:number})[] | null>([])
export const rounds = shallowRef<Round[]>([])
export const chat = shallowRef<ChatLine[]>([])
export const listening = ref(false)
export const status = ref<'entry'|'connecting'|'online'|'taken'|'offline'|'removed'>('connecting')
export const loginError = ref('')
export const toast = ref('')
export const now = ref(Date.now()/1000)
export const reaction = shallowRef<Reaction>()
const reactionReadyAt = ref(0)
const otherReadyAt = ref(0)
export const cooldown = computed(()=>otherReadyAt.value > now.value ? 1 : 0)
export const throwCooldown = computed(()=>{
  if (reactionReadyAt.value<=now.value) return 0
  return reactionReadyAt.value<otherReadyAt.value ? .5 : 1
})
let throwTimer = 0
function syncCooldown(readyAt:number, other=readyAt) {
  reactionReadyAt.value = readyAt
  otherReadyAt.value = other
  clearTimeout(throwTimer)
  // Refresh the half-second button between the regular clock ticks.
  if (readyAt<other && readyAt>now.value) {
    throwTimer = window.setTimeout(updateClock, Math.ceil((readyAt-offset)*1000-Date.now()))
  }
}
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
  if (table.value && !['hello','sync'].includes(type)) {
    const {phase,hexVote} = table.value
    if (phase==='intro' || (hexVote && type!=='hexVote')
        || (phase==='opening' && type!=='redraw' && type!=='requestHexVote')) return
  }
  if (ws?.readyState !== 1) { notify('正在连接牌桌…'); return }
  ws.send(JSON.stringify({type, ...data}))
}
export const choosing = ref(false)
export function redraw(choice:boolean|number) {
  const t = table.value, player = mine.value
  if (choosing.value || status.value!=='online' || t?.phase!=='opening' || t.watchOnly
      || player?.redraw!=='pending' || player.away || !seconds.value) return
  const data = t.hex?.id==='refresh' && typeof choice==='boolean' ? {refresh:choice}
    : t.hex?.id==='prism' && (choice===0 || choice===1) ? {index:choice} : null
  if (!data) return
  choosing.value = true
  send('redraw',{hand:t.hand,...data})
}
function clearTable() {
  table.value = undefined
  hexCatalog.value = undefined
  ownQQ.value = ''
  rounds.value = []
  ranking.value = []
  tipRanking.value = []
  chat.value = []
  reaction.value = undefined
  syncCooldown(0)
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
  const socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`)
  ws = socket
  socket.onopen = () => {
    if (socket === ws) send('hello', {...hello, manual:!!identity})
  }
  socket.onmessage = e => {
    if (socket !== ws) return
    const msg = JSON.parse(e.data)
    if (msg.type === 'loginError') {
      if (hello.token && hello.token === session.getItem(guestKey)) session.removeItem(guestKey)
      loginError.value = msg.message
      clearTable()
      status.value = 'entry'
    }
    if (msg.type === 'welcome') {
      choosing.value = false
      hexCatalog.value = msg.hexCatalog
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
      syncCooldown(msg.reactionReadyAt || 0, msg.reactionOtherReadyAt)
      table.value = msg
      if (msg.phase!=='opening' || mine.value?.redraw!=='pending') choosing.value = false
      if (!msg.me.member || !['opening','play','result'].includes(msg.phase)) {
        chat.value = []
        listening.value = false
      }
    }
    if (msg.type === 'chatStatus') listening.value = msg.live
    if (msg.type === 'chat') chat.value = [...chat.value,...msg.items].slice(-30)
    if (msg.type === 'reaction') {
      if (msg.sender === table.value?.me.id) syncCooldown(msg.readyAt, msg.otherReadyAt)
      reaction.value = msg
    }
    if (msg.type === 'ranking') {
      ranking.value = msg.items
      tipRanking.value = msg.tips ?? null
    }
    if (msg.type === 'history') rounds.value = msg.items
    if (msg.type === 'error') {
      choosing.value = false
      notify(msg.message)
    }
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
      retry = window.setTimeout(()=>connect(), 1500)
    }
  }
}
function updateClock(){
  if(!document.hidden && table.value) now.value = Date.now()/1000 + offset
}
setInterval(updateClock,150)
document.addEventListener('visibilitychange', () => {
  updateClock()
  if (!document.hidden && status.value === 'online') send('sync')
})
