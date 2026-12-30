const $ = selector => document.querySelector(selector)
const format = amount => amount.toLocaleString('en-US')
const pageSize = 12
const dialog = $('dialog')
const kickDialog = $('#kickDialog')
const settleDialog = $('#settleDialog')
const chips = $('#chips')
let snapshot
let editing
let filter = 'all'
let page = 1
let busy = false

function service(message, online = false) {
  $('#service').textContent = message
  $('#service').classList.toggle('online', online)
}

function notice(message = '', error = false) {
  $('#notice').hidden = !message
  $('#notice').textContent = message
  $('#notice').classList.toggle('error', error)
}

function lock(value) {
  busy = value
  $('#refresh').disabled = busy
  $('#settle').disabled = busy || snapshot?.settling || !snapshot?.players.length
  document.querySelectorAll('.controls button').forEach(button => {
    button.disabled = busy || (snapshot?.settling && button.classList.contains('edit'))
  })
}

function identity(container, player) {
  const avatar = container.querySelector('.avatar')
  avatar.style.backgroundPosition = `${player.avatar % 3 * 50}% ${Math.floor(player.avatar / 3) * 50}%`
  container.querySelector('b').textContent = player.name
  const info = player.qq ? `QQ ${player.qq}` : '本机游客'
  const details = container.querySelector('small')
  details.textContent = `ID ${player.id}`
  const account = document.createElement('span')
  account.textContent = ` · ${info}`
  details.append(account)
}

function render() {
  if (!snapshot) return
  const query = $('#search').value.trim().toLowerCase()
  const results = snapshot.players.filter(player => {
    if (filter === 'room' && !player.session) return false
    if (filter === 'qq' && !player.qq) return false
    if (filter === 'guest' && player.qq) return false
    return [player.name, player.qq || '', String(player.id)].some(value => value.toLowerCase().includes(query))
  })
  const pages = Math.ceil(results.length / pageSize)
  page = Math.max(1, Math.min(page, pages))
  const start = (page - 1) * pageSize
  const rows = results.slice(start, start + pageSize).map(player => {
    const row = $('#row').content.firstElementChild.cloneNode(true)
    identity(row, player)
    row.querySelector('.qq').textContent = player.qq || '本机游客'
    const presence = row.querySelector('.presence')
    presence.classList.toggle('online', player.online)
    presence.textContent = player.status || (player.online ? '在线' : '离线')
    row.querySelector('.mobile-status').textContent = player.status || ''
    row.querySelector('.amount b').textContent = format(player.stack)
    const button = row.querySelector('.edit')
    button.disabled = busy || snapshot.settling
    button.addEventListener('click', () => edit(player))
    if (player.session) {
      const kick = row.querySelector('.kick')
      kick.hidden = false
      kick.disabled = busy
      kick.addEventListener('click', () => {
        editing = player
        identity(kickDialog, player)
        kickDialog.showModal()
      })
    }
    return row
  })
  $('tbody').replaceChildren(...rows)
  $('#empty').hidden = rows.length > 0
  $('#empty').textContent = snapshot.players.length ? '没有匹配的玩家' : '还没有玩家账户'
  $('.pages').hidden = pages <= 1
  $('#range').textContent = `${start + 1}–${start + rows.length} / ${results.length} 人`
  $('#page').textContent = `${page} / ${pages}`
  $('#prev').disabled = page <= 1
  $('#next').disabled = page >= pages
}

async function readAccounts() {
  const response = await fetch('./players', {cache: 'no-store', signal: AbortSignal.timeout(4000)})
  if (!response.ok) throw new Error('读取失败')
  return response.json()
}

function show(data) {
  snapshot = data
  const online = data.players.filter(player => player.online).length
  const time = new Date().toLocaleTimeString('zh-CN', {hour12: false})
  $('#summary').textContent = `共 ${data.players.length} 人 · ${online} 人在线 · ${time} 更新`
  service(data.hand ? `第 ${data.hand} 手进行中` : '服务运行中', true)
  if (data.settling) {
    notice(data.hand ? `等待第 ${data.hand} 手结束后进行全员钻石结算…` : '正在结算全员钻石…')
  }
  render()
}

async function refresh(message = '', error = true) {
  lock(true)
  notice(message, error)
  try {
    show(await readAccounts())
    lock(false)
  } catch {
    service('连接中断')
    $('#empty').hidden = true
    notice('无法读取账户，请检查本机牌桌服务后刷新。', true)
    $('#refresh').disabled = false
  }
}

$('#settle').onclick = () => settleDialog.showModal()
$('#cancelSettle').onclick = () => settleDialog.close()
$('#confirmSettle').onclick = async () => {
  if (busy || snapshot.settling) return
  const {instance, version} = snapshot
  settleDialog.close()
  notice('正在结算全员钻石并重启牌桌…')
  const data = await submitAndRestart('./settle', {instance, version})
  if (!data) return
  if (data.players.length && data.players.every(player => player.stack === 5000)) {
    notice('全员钻石结算完成，牌桌已重启。已重新读取数据库，所有账户均为 5,000 筹码。')
  } else {
    notice('牌桌已重启，部分账户余额与结算值不同，请核对最新数据。', true)
  }
}

function roomVisible() {
  return filter === 'room' && !snapshot?.settling && !document.hidden && !busy && !document.querySelector('dialog[open]')
}

setInterval(() => {
  if (snapshot?.settling && !busy && !document.querySelector('dialog[open]')) refresh()
}, 1000)

setInterval(async () => {
  if (!roomVisible()) return
  const previous = snapshot
  try {
    const data = await readAccounts()
    if (roomVisible() && snapshot === previous) {
      show(data)
      lock(false)
    }
  } catch {
    if (roomVisible() && snapshot === previous) service('等待重连')
  }
}, 5000)

$('#cancelKick').onclick = () => kickDialog.close()
$('#confirmKick').onclick = async () => {
  const {id, name, session} = editing
  const {instance, hand} = snapshot
  lock(true)
  kickDialog.close()
  try {
    const response = await fetch(`./players/${id}/kick`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({instance, hand, session}), signal: AbortSignal.timeout(8000)
    })
    if (!response.ok) {
      const error = await response.json().catch(() => null)
      await refresh(typeof error?.detail === 'string' ? error.detail : '踢出失败，请刷新后重试。')
      return
    }
    await refresh(`已将${name}踢出房间。`, false)
  } catch {
    await refresh('暂时无法确认踢出结果，请核对房间状态。')
  }
}

function validate() {
  const amount = Number(chips.value)
  const valid = chips.validity.valid && Number.isSafeInteger(amount) && amount !== editing.stack
  $('#save').disabled = !valid || (snapshot.hand !== null && !$('#confirm').checked)
}

function edit(player) {
  editing = player
  identity(dialog, player)
  $('#current').textContent = format(player.stack)
  chips.value = player.stack
  $('#warning').hidden = snapshot.hand === null
  $('#warning span').textContent = `确认作废未结算的第 ${snapshot.hand} 手并重启`
  $('#confirm').checked = false
  validate()
  dialog.showModal()
  chips.select()
}

async function submitAndRestart(url, body) {
  lock(true)
  service('正在重启')
  let response
  try {
    response = await fetch(url, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(body), signal: AbortSignal.timeout(8000)
    })
  } catch {
    // The server can disconnect after commit. Only retry the read.
  }
  if (response && !response.ok) {
    const error = await response.json().catch(() => null)
    await refresh(typeof error?.detail === 'string' ? error.detail : '提交失败，请核对账户后重试。')
    return
  }
  const deadline = Date.now() + 20000
  while (Date.now() < deadline) {
    await new Promise(resolve => setTimeout(resolve, 450))
    let data
    try {
      data = await readAccounts()
    } catch {
      continue
    }
    if (data.instance === body.instance) continue
    show(data)
    lock(false)
    return data
  }
  service('等待连接')
  notice('暂时无法确认重启结果，请刷新核对账户余额。', true)
  $('#refresh').disabled = false
}

$('form').addEventListener('submit', async event => {
  event.preventDefault()
  if (busy || $('#save').disabled) return
  const edit = {
    instance: snapshot.instance, hand: snapshot.hand,
    expected: editing.stack, amount: Number(chips.value)
  }
  dialog.close()
  notice('正在保存筹码并重启牌桌…')
  const data = await submitAndRestart(`./players/${editing.id}`, edit)
  if (!data) return
  const player = data.players.find(account => account.id === editing.id)
  if (player?.stack === edit.amount) {
    notice(`已重启牌桌，${player.name}的筹码已从 ${format(edit.expected)} 更新为 ${format(edit.amount)}。`)
  } else {
    notice('牌桌已重启，账户余额与输入值不同，请核对最新数据。', true)
  }
})

$('.filters').addEventListener('click', event => {
  if (!event.target.dataset.filter) return
  filter = event.target.dataset.filter
  document.querySelectorAll('[data-filter]').forEach(button => {
    button.setAttribute('aria-pressed', String(button.dataset.filter === filter))
  })
  page = 1
  render()
  if (filter === 'room' && !busy) refresh()
})
$('#search').oninput = () => { page = 1; render() }
$('#prev').onclick = () => { page--; render() }
$('#next').onclick = () => { page++; render() }
$('#refresh').onclick = () => refresh()
$('#cancel').onclick = () => dialog.close()
$('form').oninput = validate
$('#address').textContent = location.host
refresh()
