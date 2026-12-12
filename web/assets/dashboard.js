const $ = id => document.getElementById(id)
function node(tag, text, cls) {
  const el = document.createElement(tag)
  if (text != null) el.textContent = text
  if (cls) el.className = cls
  return el
}
function setText(id, value) {
  if ($(id).textContent !== value) $(id).textContent = value
}
const mapView = createMap(showDetails)
const rows = new Map(), scouts = new Map(), previousGifts = new Map()
let state, selected, timer, reviewing = false, connected = false, pending = false
let replay = true, unlocking = null, dispatchMode = null
const local = ['127.0.0.1','localhost','[::1]'].includes(location.hostname)

function toast(symbol, text) {
  clearTimeout(timer)
  $('toast').replaceChildren(icon(symbol), node('span', text))
  $('toast').hidden = false
  timer = setTimeout(() => $('toast').hidden = true, 4400)
}

function statusFor(s) {
  if (s.status === 'changed') return ['changed', s.wish, 'mail']
  if (s.status === 'delivered') return s.happy ?
    ['delivered', s.delivered_gift, 'check'] : ['missed', s.delivered_gift, 'alert']
  if (s.status === 'fixed') return s.gift === s.wish ?
    ['fixed', s.gift, 'gift'] : ['transit', s.wish, 'send']
  return ['planned', s.gift, null]
}
function manifest(s) {
  const [cls, label, symbol] = statusFor(s)
  if (!rows.has(s.id)) {
    const row = node('button')
    row.onclick = () => showDetails(s.id)
    rows.set(s.id,row)
    $('stops').append(row)
  }
  const row = rows.get(s.id)
  const key = JSON.stringify([cls,label,s.note])
  if (row.dataset.key === key) return
  row.dataset.key = key
  row.className = 'stop '+cls
  const copy = node('span',null,'description')
  const shortLabel = cls==='changed' ? label : label.replace(/ \([^()]*\)$/, '')
  copy.append(node('b',s.child),node('small',shortLabel))
  row.replaceChildren(node('span',String(s.id).padStart(2,'0'),'num'),toy(s.wish || s.gift),
    copy, symbol ? icon(symbol) : node('span',null,'indicator'))
  const status = {changed:'New letter',missed:'Original gift delivered',delivered:'Delivered',
    fixed:'On the sleigh',transit:'Courier en route',planned:'Packed'}[cls]
  row.title = [s.child,status,label].join(' · ')
  row.setAttribute('aria-label','Stop '+s.id+' · '+row.title)
}

function showDetails(id) {
  selected = id
  const stop = state.stops.find(s=>s.id===id)
  const shop = state.shops.find(p=>p.id===id)
  const title = node('h2', stop ? stop.child : shop.name)
  title.id = 'detailName'
  const box = $('detailContent')
  if (stop) {
    const courier = state.couriers.find(c=>c.stop_id===id && !c.done)
    const remaining = Math.max(0,Math.ceil(stop.eta-state.clock))
    const eta = stop.status==='delivered' ? 'Delivered' : 'Arrival in '+remaining+' min'
    box.replaceChildren(toy(stop.wish || stop.gift),title,node('p','Stop '+id+' · '+stop.street+' · '+eta),
      node('b',stop.gift))
    if (stop.status==='changed') box.append(node('p','New wish · '+stop.wish))
    else if (courier) box.append(node('p',courier.new_gift+' from '+courier.shop+' will replace this gift at stop '+courier.meet_stop_id+'.'))
    else if (stop.status==='fixed') box.append(node('p','The new gift is on the sleigh.'))
    else if (stop.note && stop.status==='planned') box.append(node('p',stop.note))
    const original = previousGifts.get(stop.child)
    if (original && original!==stop.gift) box.append(node('p','Previously packed · '+original))
  } else {
    const nearby = state.couriers.filter(c=>c.shop===shop.name)
    box.replaceChildren(sprite('shop'),title,node('p',shop.district+' · Toy shop'))
    for (const c of nearby) box.append(node('p',c.new_gift+' · '+(c.done?'Handed off':'Courier en route')+' at stop '+c.meet_stop_id))
    if (!nearby.length) box.append(node('b','No pickups yet.'))
  }
  if (!$('details').open) $('details').showModal()
}

function scout(district, text, cls='', info='') {
  if (!scouts.has(district)) {
    const el = node('div')
    el.append(sprite('elf',['','blue','pink'][scouts.size]),node('b',district),node('small'))
    $('scouts').append(el)
    scouts.set(district,el)
  }
  const el = scouts.get(district)
  el.lastChild.textContent = text
  el.lastChild.className = cls
  el.title = info
}
function idleScouts() {
  for (const district of scouts.keys()) scout(district,'Standing by')
}

function controls() {
  const finished = state && state.stops.every(s=>s.status==='delivered')
  const enabled = local && connected && !pending && state
  $('start').disabled = !enabled || finished
  $('reset').disabled = !enabled || state.busy
  $('reset').title = state?.busy ? 'Wait for the elf to finish' : 'Reset route (R)'
  $('slower').disabled = !enabled || finished || state.speed<=.1
  $('faster').disabled = !enabled || finished || state.speed>=5
  const action = state?.running ? 'Pause' : finished ? 'Complete' : state?.clock ? 'Resume' : 'Start route'
  if ($('start').lastElementChild.textContent!==action) {
    $('start').replaceChildren(icon(state.running?'pause':finished?'check':'play'), node('span',action))
    $('start').title = action+(state.running?' (P)':' (S)')
  }
  const next = state?.stops.find(s=>s.status!=='delivered')
  setText('routeStatus', !connected ? 'Connecting…' : !local ? 'View only' : finished ?
    'Route complete' : state.running ? 'Next · '+next.child : state.clock ? 'Paused' : 'Ready to fly')
}

function render(next) {
  const prev = state
  state = next
  const {happiness,total,stops,clock,speed,mode} = state
  const count = stops.filter(s=>s.status==='delivered').length
  const mins = Math.floor(clock)
  setText('clock', (9+Math.floor(mins/60))+':'+String(mins%60).padStart(2,'0')+' PM')
  setText('speed', Number((speed/.4).toFixed(2))+'×')
  setText('stopCount',count+'/'+total)
  $('stopCount').title = count+' gifts delivered'
  setText('mode',dispatchMode === 'scripted' && mode==='live' ? 'Pip · Scripted fallback' :
    mode==='live' ? 'Pip · Live dispatch' : 'Pip · Scripted demo')
  if (prev?.happiness!==happiness || prev?.total!==total) {
    setText('score',happiness+'/'+total)
    for (let i=0;i<total;i++) {
      const old = $('hearts').children[i]
      const full = i<happiness
      if (old && old.classList.contains('filled')===full) continue
      const heart = sprite('heart',full?'':'empty')
      if (full) heart.classList.add('filled')
      if (old) old.replaceWith(heart)
      else $('hearts').append(heart)
    }
  }
  for (const shop of state.shops) if (!scouts.has(shop.district)) scout(shop.district,'Standing by')
  stops.forEach(manifest)
  mapView(state)
  controls()
  if ($('details').open && (Math.ceil(clock)!==Math.ceil(prev?.clock) ||
      stops.some((s,i)=>s.status!==prev?.stops[i].status || s.gift!==prev?.stops[i].gift))) showDetails(selected)
  if (count!==total) reviewing=false
  $('finale').hidden = count!==total || reviewing
  $('markers').inert = !$('finale').hidden
  if (count===total) {
    setText('finalScore',happiness+'/'+total)
    setText('finalMessage',happiness===total ? 'Every child got their wish.' : happiness+' wishes fulfilled out of '+total+'.')
  }
}

function empty(id,title,detail) {
  const el = node('div',null,'empty')
  el.append(id==='feed'?sprite('mailbox'):icon('terminal'),node('b',title),node('p',detail))
  $(id).replaceChildren(el)
}
function clearFeed() {
  empty('feed','Waiting for letters','Write a letter to change a gift and watch Pip find a replacement.')
  empty('tools','No tool calls yet','Pip’s calls and results will appear here when a letter arrives.')
  idleScouts()
  previousGifts.clear()
  unlocking = dispatchMode = null
  $('auth').close()
  $('toast').hidden = true
}
function appendLog(id,entry) {
  const el = $(id)
  el.querySelector('.empty')?.remove()
  const follow = el.scrollHeight-el.scrollTop-el.clientHeight<40
  el.append(entry)
  if (el.children.length>300) el.firstChild.remove()
  if (follow) el.scrollTop = el.scrollHeight
}
function activity(ev,symbol,title,body='',color='ice') {
  const entry = node('article',null,'entry')
  entry.style.setProperty('--accent','var(--'+color+')')
  const copy = node('div')
  copy.append(node('b',title))
  if (body) copy.append(node('p',body))
  entry.append(symbol==='elf'?sprite('elf'):icon(symbol),copy)
  if (ev.ts) entry.append(node('time',new Date(ev.ts*1000).toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'})))
  appendLog('feed',entry)
}
function toolLog(ev) {
  const result = ev.type==='tool_result'
  const data = result ? ev.result : ev.args
  const item = node('details')
  const summary = node('summary',(result?'← ':'→ ')+ev.name)
  const detail = result ? data.error || data.message || data.packed_gift ||
    (data.in_stock ? data.in_stock.length+' in stock' : data.best ? 'Meet at stop '+data.best.meet_stop_id : 'Done') :
    Object.values(data || {}).join(' · ')
  summary.append(node('small',detail))
  item.append(summary,node('pre',JSON.stringify(data,null,2)))
  appendLog('tools',item)
}
function onEvent(ev) {
  const {type,child,district,message} = ev
  switch(type) {
    case 'state':
      connected = true
      setText('connection','Connected')
      $('connection').classList.add('online')
      render(ev)
      replay=false
      if (unlocking && ev.busy && !$('auth').open) $('auth').showModal()
      if (!ev.busy) { unlocking=null; $('auth').close() }
      break
    case 'reset':
      clearFeed()
      $('details').close()
      reviewing=false
      break
    case 'letter':
      idleScouts()
      activity(ev,'mail','New letter from '+child,'“'+ev.wish+'”','coral')
      if (!replay) toast('mail',child+' asks for “'+ev.wish+'”')
      break
    case 'auth_requested':
      unlocking=child
      setText('authText',message)
      if (!replay) $('auth').showModal()
      break
    case 'auth_ok':
      unlocking=null
      $('auth').close()
      activity(ev,'fingerprint','Keys unlocked',ev.by,'mint')
      break
    case 'dispatch_started':
      dispatchMode=ev.mode
      unlocking=null
      $('auth').close()
      break
    case 'thinking': activity(ev,'elf','Pip',ev.text); break
    case 'tool_call': case 'tool_result':
      if (type==='tool_result' && ev.name==='get_child' && ev.result?.ok) {
        previousGifts.set(ev.result.child,ev.result.packed_gift)
      }
      toolLog(ev)
      break
    case 'scout_started': scout(district,'Searching…','searching',ev.query); break
    case 'scout_fallback': scout(district,'Checking stock','searching'); break
    case 'scout_result': {
      const available = ev.found.filter(f=>f.in_stock)
      const text = available.length ? available.length+' in stock' : ev.found.length?'Sold out':'No match'
      scout(district,text,available.length?'found':'',ev.found.map(f=>f.item+' · '+f.qty+' left').join('\n'))
      break
    }
    case 'route_updated': {
      const old = previousGifts.get(child)
      const change = old && old!==ev.new_gift ? old+' → '+ev.new_gift : ev.new_gift
      activity(ev,'send',child+'’s new gift is on its way',change+'\nThe courier from '+ev.shop+' reaches stop '+ev.meet_stop_id+' ('+ev.meet_child+') in '+Math.round(ev.courier_min)+' min.','gold')
      if (!replay) toast('send',child+' · '+change)
      break
    }
    case 'reply': activity(ev,'mail','Pip to '+child,message); break
    case 'handoff':
      activity(ev,'gift','Handoff at stop '+ev.at_stop,child+'’s '+ev.gift+' is on the sleigh.','mint')
      if (!replay) toast('gift',child+'’s gift is on the sleigh')
      break
    case 'delivered': activity(ev,'check','Delivered to '+child,ev.gift,ev.happy?'mint':'gold'); break
    case 'night_over': activity(ev,'gift','Route complete',ev.happiness+'/'+ev.total+' wishes fulfilled','mint'); break
    case 'error': case 'fallback':
      unlocking=null
      $('auth').close()
      activity(ev,'alert',type==='error'?'Dispatch error':'Backup elf',message,'coral')
      if (!replay) toast('alert',message)
      break
    case 'dispatch_done':
      if (!ev.ok) activity(ev,'alert','Dispatch interrupted','','coral')
      break
  }
}

async function control(action) {
  if (!local || pending || !connected) return
  pending=true
  controls()
  try {
    const response = await fetch('/api/control',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action})})
    const result = await response.json()
    if (!result.ok) toast('alert',result.error || 'Could not update route.')
    else if (action!=='reset') Object.assign(state,{running:result.running,speed:result.speed})
  } catch { toast('alert','Could not reach the sleigh. Check the connection.') }
  finally { pending=false; controls() }
}
$('start').onclick=()=>control(state.running?'pause':'start')
for (const id of ['slower','faster']) $(id).onclick=()=>control(id)
$('reset').onclick=()=>$('confirm').showModal()
$('confirm').onclose=()=>{
  if ($('confirm').returnValue==='reset') control('reset')
  $('confirm').returnValue=''
}
$('review').onclick=()=>{ reviewing=true; $('finale').hidden=true; $('markers').inert=false }
$('auth').oncancel=e=>e.preventDefault()
document.addEventListener('keydown',e=>{
  if (e.repeat || e.metaKey || e.ctrlKey || e.altKey || document.querySelector('dialog[open]')) return
  switch(e.key.toLowerCase()) {
    case 's': if (!state?.running) $('start').click(); break
    case 'p': if (state?.running) $('start').click(); break
    case 'r': $('reset').click(); break
  }
})
for (const tab of ['activityTab','toolsTab']) $(tab).onclick=()=>{
  for (const [button,stream] of [['activityTab','feed'],['toolsTab','tools']]) {
    $(button).setAttribute('aria-pressed',button===tab)
    $(stream).hidden=button!==tab
    if (button===tab) $(stream).scrollTop=$(stream).scrollHeight
  }
}
const panels = document.querySelectorAll('[data-view]')
for (const btn of panels) btn.onclick=()=>{
  document.body.dataset.panel=btn.dataset.view
  for (const other of panels) other.setAttribute('aria-pressed',other===btn)
}
$('expand').hidden=!document.fullscreenEnabled
$('expand').onclick=async()=>{
  try {
    if (document.fullscreenElement) await document.exitFullscreen()
    else await document.documentElement.requestFullscreen()
  } catch { toast('alert','Fullscreen isn’t available in this window.') }
}
document.onfullscreenchange=()=>{
  const title = document.fullscreenElement?'Exit fullscreen':'Enter fullscreen'
  $('expand').title=title
  $('expand').setAttribute('aria-label',title)
  $('expand').replaceChildren(icon(document.fullscreenElement?'shrink':'expand'))
}

// The server sends history before the first state on every connection.
clearFeed()
const stream = new EventSource('/api/events')
stream.onopen=()=>{ replay=true; clearFeed() }
stream.onmessage=e=>onEvent(JSON.parse(e.data))
stream.onerror=()=>{
  connected=false
  $('auth').close()
  setText('connection','Reconnecting')
  $('connection').classList.remove('online')
  controls()
}

