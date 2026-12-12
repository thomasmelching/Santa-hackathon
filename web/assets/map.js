// All dynamic positions come from the server's 0–100 grid. The winter scenery is
// painted once at low resolution and scales with the map, including in fullscreen.
sprites.cottage = [
  '.............DDDD....',
  '.........WW..CBBC....',
  '........WIIW..BB.....',
  '.......WWRRWW.BB.....',
  '......WWRPRRWWBB.....',
  '.....IWRPRRRRIWW.....',
  '....IWRPRRRRRRIWW....',
  '...WWRPRRRRRRRRIWW...',
  '..WWRrrrrrrrrrrrrWW..',
  '.IWWWWWWWWWWWWWWWWII.',
  '..CCCICCCCCICCCCCCC..',
  '...BTAAAAABAAAAATB...',
  '...BTYAYABBBAAYATB...',
  '...BBYBYABgBAYBYBB...',
  '...BTAAAABGBATAATB...',
  '...BBTTTBBgBBBBBBB...',
  '..WIIIIIIWWWIIIIIIW..',
  '..CCCCCCCCCCCCCCCCC..',
]
sprites.shop = [
  '..WWWWWWWWWWWWWWWW..',
  '..ICCCCCCCCCCCCCCI..',
  '...DggggggggggggD...',
  '...DGGGYYYYYYGGGD...',
  '...DggggggggggggD...',
  '..RRWWRRWWRRWWRRWW..',
  '.RRRWWRRWWRRWWRRWWW.',
  '.rrrCCrrCCrrCCrrCCC.',
  '..r.CC.rr.CC.rr.CC..',
  '..DYYYYYYYTTEggggD..',
  '..DYAAAYYYTTEgUHgD..',
  '..DYAAAYYYTTEggggD..',
  '..DBBBBBBBBTEggAgD..',
  '..DgggggggggEggggD..',
  '.WIIIIIIIIIWWIIIIIW.',
]
sprites.mailbox = [
  '.........................WWWWWWWWWW.....',
  '.................WWWWWWWWWIIIIIIIIIWW...',
  '...............WIICCCCCCCRRRRRRRRRRIW...',
  '..............WCRRRRRRRRRRRRRRPRRRRRr...',
  '.............WCRrrrrrrRRRRRRRRAAAAAAA...',
  '.............CrrKKKKKrrRRRRRRYAYYYYYA...',
  '.............CrKKKKKKKrRRRRRRYAAAAAAA...',
  '.............CrKKKKKKKrRRRRRRYRRRRRRr...',
  '.........IIIIIIIIIIIIKrRRRRRRYRRRRRRr...',
  '........IWWWWWWWWWWICCrRRRRRRYRRRRRRr...',
  '.......ICWWWWWWWWIWC.CrRRRRRYYYRRRRRr...',
  '......IWWCCWWWWICWWC.CrRRRRRAYARRRRRr...',
  '.....IWWWWWCCCCWWWWC.CrRRRRRRARRRRRRr...',
  '....IWWWWWIWWWWIWWIC.Crrrrrrrrrrrrrrr...',
  '...IWWWWICWWWWWWCICC.rrrrrrrrrrrrrrr....',
  '...CCCCCCCCCCCCCCCCC.BBBBBBBBBBBBBBB....',
  '..LLLLLLLLLLLLLLLLLL.BBBBBBBBBBBBBBB....',
  '.......................BBTTBB...........',
  '.......................BBTTBB...........',
  '.......................BBTTBB...........',
  '.......................BBTTBB...........',
  '......................IBBTTBB...........',
  '.................IIIIIICCCCCCIII........',
  '.............IIIIWWWWWWWWWWWWWWIII......',
  '............CCCCCCCCCCCCCCCCCCCCCCC.....',
]
colors.berry = { R:'#c03867', r:'#872657', P:'#f96c86' }
colors.indigo = { R:'#555ac1', r:'#333a82', P:'#a699fd' }
colors.pine = { R:'#0e947f', r:'#0f5360', P:'#4ed1ba' }

function paintVillage(canvas, state) {
  const scale = Math.max(1.4, Math.min(canvas.clientWidth, canvas.clientHeight) / 308)
  const w = canvas.width = Math.round(canvas.clientWidth / scale)
  const h = canvas.height = Math.round(canvas.clientHeight / scale)
  if (!w || !h) return
  const ctx = canvas.getContext('2d')
  let seed = 24
  const rand = () => (seed = seed * 16807 % 2147483647) / 2147483647
  function box(x, y, width, height, color) {
    ctx.fillStyle = color
    ctx.fillRect(Math.round(x), Math.round(y), Math.round(width), Math.round(height))
  }
  function oval(x, y, rx, ry, color) {
    for (let j = -ry; j <= ry; j++) {
      const r = Math.round(rx * Math.sqrt(1 - (j / ry)**2))
      box(x-r, y+j, r*2+1, 1, color)
    }
  }
  box(0, 0, w, h, '#cce5fa')
  for (let i = 0; i < w*h/130; i++) {
    const x = rand()*w, y = rand()*h
    oval(x, y, 2+rand()*10, 1+Math.floor(rand()*3), rand()>.5 ? '#d8edff' : '#c2dff7')
    box(x, y+4, 2, 1, '#effaff')
  }

  // Snow banks, ice and glints on the river.
  const river = y => w*(.393 + .03*Math.cos(y/h*13) - .15*Math.max(0, y/h-.46)
    - .105*Math.exp(-(((y/h-.66)/.104)**2)))
  const bridges = [.09,.356,.61,.91]
  for (let y = 0; y < h; y++) {
    const x = river(y)
    const r = 8 + Math.round(Math.sin(y*.28)+rand())
    box(x-r-5,y,2*r+10,1,'#adceec')
    box(x-r-4,y,2*r+8,1,'#f6fcff')
    box(x-r-1,y,2*r+2,1,'#548fcc')
    box(x-r,y,2*r,1,'#74beec')
    box(x-r+1,y,2*r-3,1,'#82d5f6')
    if (rand() < .38) box(x-r+rand()*10,y,rand()*6+2,1,'#c1efff')
  }
  for (const f of bridges) {
    const y = h*f, x = river(y)
    box(x-17,y-6,34,14,'#785269')
    for (let i = -16; i<17; i+=3) box(x+i,y-5,2,11,'#db9765')
    for (const j of [-6,5]) {
      box(x-17,y+j,34,2,'#934f43')
      box(x-17,y+j-1,34,1,'#fffbf4')
      for (const i of [-16,14]) {
        box(x+i,y+j-3,3,5,'#824954')
        box(x+i-1,y+j-4,5,2,'#f1fbff')
      }
    }
  }
  function pine(x,y,size,festive=false) {
    const shadow = festive ? '#7fa8cb' : '#96bde4'
    oval(x+1,y,size+1,Math.ceil(size/3),shadow)
    box(x-1,y-6,3,7,'#755469')
    const n = festive ? 5 : 3
    const step = festive ? 7 : Math.ceil(size*.78)
    const top = y-step*n-4
    const edge = festive ? '#12495a' : '#246079'
    for (let j=n; j>0; j--) {
      const r = Math.round(size*(.38+.62*j/n))
      const base = top + j*step
      for (let k=0;k<r+2;k++) {
        const half = Math.max(1,Math.round(k*r/(r+1)))
        const level = base-r+k
        box(x-half,level,half*2+1,1,edge)
        box(x-half+1,level,half,1,festive ? '#1ba070' : '#3b9a9e')
        box(x+1,level,half-1,1,festive ? '#09745d' : '#27778a')
        if (k < r * (festive ? .42 : .65)) {
          box(x-half,level,half*2+1,1,'#f5fcff')
          box(x+1,level,half,1,'#aed7f3')
        }
      }
      box(x-r+2,base+2,2*r-3,1,edge)
      if (festive) {
        for (let i=-r+3;i<=r-3;i+=4) {
          const color = ['#fff56b','#ff505e','#65dbff','#ffa342'][(i+r+j*3)%4]
          box(x+i-1,base-Math.round(Math.abs(i)*.36),2,2,color)
        }
      }
    }
    if (festive) {
      const sy = top-6
      for (const [j,r] of [0,1,1,5,4,3,2,3,3,2].entries()) {
        box(x-r,sy+j,2*r+1,1,j>5?'#f99e30':'#ffd947')
      }
      box(x-2,sy+3,4,2,'#fff8b8')
      for (let i=0;i<5;i++) {
        const left = x+(i<3?-16:0)+i*4, base = y-4+(i%2)*3
        box(left,base,6,5,['#ce284d','#346db8','#ed6433','#b52240','#fc4564'][i])
        box(left+2,base-1,2,6,'#ffda64')
      }
    }
  }
  const points = [state.workshop, ...state.stops, ...state.shops]
  const forest = []
  // More trees around the perimeter, with clearings at every address.
  for (let i=0;i<w*h/180;i++) {
    const x=rand()*w, y=rand()*(h+15), size=4+Math.floor(rand()*6)
    if (Math.abs(x-river(y))<18 || Math.hypot(x-w*.5,y-h*.51)<35) continue
    if (points.some(p=>Math.abs(x-p.x*w/100)<18 && Math.abs(y-p.y*h/100-5)<18)) continue
    if (Math.min(x,y,w-x,h-y)>24 && rand()>.28) continue
    if (forest.some(p=>Math.abs(p.x-x)<size+1 && Math.abs(p.y-y)<size+2)) continue
    forest.push({x,y,size})
  }
  forest.sort((a,b)=>a.y-b.y).forEach(p=>pine(p.x,p.y,p.size))
  const cx=w*.50, cy=h*.51
  oval(cx,cy+14,25,10,'#aac6e7')
  oval(cx,cy+12,24,10,'#f6fcff')
  pine(cx,cy+14,18,true)
}

function createMap(onSelect) {
  const town = document.getElementById('town')
  const land = document.getElementById('land')
  const paths = document.getElementById('paths')
  const markers = document.getElementById('markers')
  const sleigh = document.getElementById('sleigh')
  const snow = document.getElementById('snow')
  const ctx = snow.getContext('2d')
  const reduced = matchMedia('(prefers-reduced-motion: reduce)')
  const houses = new Map(), couriers = new Map()
  let current, lastTime = 0
  const position = (el, p) => {
    el.style.left = p.x+'%'
    el.style.top = p.y+'%'
  }
  function path(className) {
    const line = document.createElementNS(paths.namespaceURI,'polyline')
    line.classList.add(className)
    paths.append(line)
    return line
  }
  const track = path('track'), dots = path('dots'), traveled = path('traveled')
  const coords = points => points.map(p => p.x+','+p.y).join(' ')
  paths.setAttribute('viewBox','0 0 100 100')
  paths.setAttribute('preserveAspectRatio','none')

  function pin(p, className, picture) {
    const el = document.createElement('button')
    el.className = 'marker '+className
    el.append(picture)
    position(el,p)
    el.onclick = () => onSelect(p.id)
    markers.append(el)
    return el
  }

  function draw() {
    if (!current || !town.clientWidth) return
    paintVillage(land, current)
    snow.width = town.clientWidth
    snow.height = town.clientHeight
  }
  new ResizeObserver(draw).observe(town)
  const flakes = Array.from({length: 85}, () => ({
    x: Math.random(), y: Math.random(), size: 1+Math.floor(Math.random()*3)
  }))
  function snowfall(t) {
    if (reduced.matches) return
    if (town.clientWidth && t-lastTime>40) {
      lastTime=t
      ctx.clearRect(0,0,snow.width,snow.height)
      ctx.fillStyle='rgba(255,255,255,.85)'
      for (const f of flakes) {
        const x=f.x*snow.width+Math.sin(f.y*35+t*.0008)*9
        const y=(f.y*snow.height+t*.008*f.size)%snow.height
        ctx.fillRect(x,y,f.size,f.size)
      }
    }
    requestAnimationFrame(snowfall)
  }
  reduced.addEventListener('change', () => {
    if (!reduced.matches) requestAnimationFrame(snowfall)
  })
  requestAnimationFrame(snowfall)

  function init(state) {
    draw()
    const points = coords([state.workshop, ...state.stops])
    for (const line of [track,dots]) line.setAttribute('points',points)
    for (const p of state.shops) {
      const shop = pin(p,'shopPin',sprite('shop'))
      shop.title = p.name+' · '+p.district
      shop.setAttribute('aria-label',shop.title)
    }
    for (const p of state.stops) {
      const house = pin(p,'house',sprite('cottage', [null,'indigo','pine','berry'][(p.id-1)%4]))
      const label = document.createElement('span')
      const num = document.createElement('b')
      num.textContent = p.id
      label.append(num, p.child)
      house.append(label)
      houses.set(p.id,house)
    }
  }

  return state => {
    const previousX = current?.sleigh.x
    current = state
    if (!houses.size) init(state)
    const visited = state.stops.filter(s=>s.status==='delivered')
    traveled.setAttribute('points',coords([state.workshop, ...visited, state.sleigh]))
    position(sleigh,state.sleigh)
    if (state.clock === 0 || previousX !== state.sleigh.x) {
      sleigh.classList.toggle('west',state.clock > 0 && state.sleigh.x < previousX)
    }
    sleigh.classList.toggle('flying',state.running)
    for (const s of state.stops) {
      const el = houses.get(s.id)
      el.dataset.status = s.status
      el.title = s.child+' · '+(s.wish || s.gift)
      el.setAttribute('aria-label','Stop '+s.id+' · '+el.title)
    }
    const active = state.couriers.filter(c=>!c.done)
    for (const [id, marker] of couriers) {
      if (!active.some(c=>c.id===id)) {
        marker.pin.remove()
        marker.line.remove()
        couriers.delete(id)
      }
    }
    for (const c of active) {
      if (!couriers.has(c.id)) {
        const line = path('courierPath')
        line.setAttribute('points',coords([c.from,c.to]))
        const el = pin({...c,id:c.stop_id},'courier',sprite('elf'))
        el.title = c.new_gift+' · Handoff at stop '+c.meet_stop_id
        el.setAttribute('aria-label',el.title)
        couriers.set(c.id,{pin:el,line})
      }
      const el = couriers.get(c.id).pin
      position(el,c)
      el.classList.toggle('waiting',c.progress===1)
    }
  }
}
