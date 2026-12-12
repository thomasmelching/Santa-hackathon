// Small, local sprites shared by the map, manifest and letter. One character per pixel.
const palette = {
  K:'#141833', D:'#333a58', L:'#788aa7', C:'#c2d6ed', W:'#fffdf5', I:'#e4f6ff',
  r:'#a02238', R:'#f4414c', P:'#ff8681', p:'#cc555b', O:'#ef782e', A:'#ffb83c', Y:'#ffea79',
  B:'#975037', b:'#693443', T:'#d68745', F:'#ffbb85', S:'#ffddaa', E:'#8f422d',
  g:'#08605f', G:'#13ba86', M:'#75efaf', n:'#334397', H:'#4c8afa', U:'#85d9ff', V:'#bd8bff'
}

const sprites = {
  santa: [
    '......rrrrrrr.....',
    '.....rRRRRRPRr....',
    '....rRRRRRRRPPr...',
    '...rRrrRRRRRRPRr..',
    '..rRr.rRRRRRRRRr..',
    '..rr.WWWWWWWWWWWW.',
    '.WWW.WWIIIIIIIIWW.',
    '.WIW.CFFFFFFFFFFC.',
    '.....WSKKSSSSKKSW.',
    '....WWSKKSSSSKKSWW',
    '....WFPFFWPPWFFPFW',
    '....WWWWWWWWWWWWWW',
    '....IWWWWrbbrWWWWI',
    '.....CWWWPPPPWWWC.',
    '......CIWWWWWWIC..',
    '.......CCIIIICC...',
    '.........CCCC.....'],
  elf: [
    '.......gggg....',
    '......gMMGGg...',
    '.....gMMGGGGg..',
    '....gMGGGGggg..',
    '...gGGGggg..Y..',
    '..gMMGGGGGgYYY.',
    '..ggggggggg.Y..',
    '...BBBTBTBB....',
    'FF.BSSSSSSB.FF.',
    '.FFSKKSSKKSFF..',
    '..FSKKSSKKSF...',
    '...SPFSSFPS....',
    '....FSbbSF.....',
    '...gGGFFGGg....',
    '..gMGGbYbGGg...'],
  train: [
    '........RRRRRRR.',
    '..DDDD..rrrrrrr.',
    '...DK...rY.WWr..',
    '...DD...rYUWWr..',
    '..AAAAAArYYYYr..',
    '.YHHHHHHrRrRRr..',
    '.AUnnHnHrRrYRr..',
    '.AHnnHnHrRrRRr..',
    'RRRRRRRRRRRRRRR.',
    '.rKKKrrrKKKKKrr.',
    '.KLYLK.KLRYRLK..',
    '..KKK..KRLYLRK..',
    '........KKKKK...'],
  art: [
    '.......AA......',
    '.BBBBBBTTBBBBB.',
    '.SWWWWWWWWWWWS.',
    '.SWWHHHHWWWWWS.',
    '.SWHUUUUUWHWWS.',
    '.SWUUUYAUUUWWS.',
    '.SWUGGGAUGGWWS.',
    '.SWGGgGGGGgWWS.',
    '.SWggggggggWWS.',
    '.SSSSSSSSSSSSS.',
    'TTTTTTTTTTTTTTT',
    'BBBBBBBBBBBBBBB',
    '...TA..BT..TA..',
    '..TB...BT...TB.',
    '..TA........TA.'],
  ball: [
    '.....DDDDD.....',
    '...DDKKKKKDC...',
    '..CIIKKKKKIWC..',
    '.CWWIICCCIIWWC.',
    '.IWWWICWCIIWII.',
    'DIWWICKKKCIWIID',
    'KKCCIKKKKKICCKK',
    'KKKCIKKKKKICKKK',
    'DKKWIICKKIIWIKD',
    '.CKWICCCCIWICD.',
    '.CIICWIIICIICC.',
    '..LCCIIIICKKL..',
    '...LKKCCKKKL...',
    '.....LLLLL.....'],
  scope: [
    '............nH..',
    '..........AHHUn.',
    '........nAYHnHU.',
    '......nHnAYHnnHn',
    '....AYHHHnAHnnn.',
    '...HnAYHHnn.n...',
    '.CHHnnAHn.......',
    'LCnnn.DDK.......',
    '.L...DYYD.......',
    '.....DLLD.......',
    '....L.DD.L......',
    '...LD.DD.DL.....',
    '..LD..DD..DL....',
    '..L...LL...L....'],
  puzzle: [
    '...HH....YY....',
    '..HUUH..YAAY...',
    '...HH....YY....',
    'HHHHHHHYYYYYYY.',
    'HUUHHHHYAAAYYY.',
    'HUHHHnnnYAAAYY.',
    'HHHHHnnnYAAAAA.',
    'nnGGnnnAArrAAA.',
    'GGMMGGGRRPPRRR.',
    'GMGGGGGRRRRPRR.',
    'GGGGGgggRRRRRR.',
    'GGGGGgggRRRRrr.',
    'gggggggrrrrrrr.'],
  skate: [
    '..CCCCCC.......',
    '..IWWWWC.......',
    '..IWWWDDD......',
    '..IWWWWWL......',
    '..IWWWDDDL.....',
    '..IWWWWWWCL....',
    '..IWWWWDDCWCC..',
    '..CIWWWWWWWWWC.',
    '..LCCCCCCCCCCL.',
    '..DDDDDDDDDDDD.',
    '...L......L...C',
    '...L......L..CL',
    '.ICCCCCCCCCCCL.'],
  bear: [
    '..BBB.....BBB..',
    '.BAATB...BTAAE.',
    '.ATBBTTTTTBBTA.',
    '.BBTAAAAAATBBE.',
    '..TAAAAAAAATT..',
    '..TAKASSSAKTT..',
    '..TAAFSKSSATT..',
    '...BTASSSATB...',
    '.BTTBRRRRRBTTB.',
    'TAAATRRARRTAATB',
    'BAATTSFFFSBTAAB',
    '.BBTTSFFFFBTBB.',
    '.BTATBSSSBTATB.',
    '.ASSTBBBBBTSSA.',
    '.BTTB.....BTTB.'],
  kit: [
    '........CCCCC..',
    '..BBBB...C.C...',
    '..AAAA...C.C...',
    '...II....C.C...',
    '...IC....IUC...',
    '...IC...I.UUC..',
    '..I.CC.IUUUHHU.',
    '..ICCUIUHHUHHU.',
    '.IMMGICHHHHHHU.',
    '.CMGGGCnnnnnn..',
    'IMMGGGGC.......',
    'CGGGGGgC.......',
    '.CCCCCC........'],
  uke: [
    '...........BBT.',
    '..........BTYTB',
    '..........TYTB.',
    '.........BFB...',
    '........BFB....',
    '.....TTBFB.....',
    '....TAEFBTT....',
    '....TABBAYT....',
    '..TTAKKKAAT....',
    '.TAATKKATB.....',
    'TAAFTAATB......',
    'TABFTTTTB......',
    'TAABBTTB.......',
    '.TATTTB........',
    '..BBBB.........'],
  car: [
    '.....RRRRRR....',
    '....rPUKIIPr...',
    '...rPUIKIIUPr..',
    '.RRRRRRRRRRRRR.',
    'RAARRRrRRYRRRYR',
    'RRKKKRRRRRKKKRR',
    'rKLCLKrrrKLCLKr',
    '..KKK.....KKK..'],
  robot: [
    '.......RR......',
    '.......LL......',
    '...CCCCCCCCCC..',
    '..CHHHHHHHHHHC.',
    '.ACnWUKKKWUUnCA',
    '.ACnWUKKKWUUnCA',
    '..CHHHHHHHHHHC.',
    '...CCCCCCCCCC..',
    '......LLLL.....',
    '.CCCHHHHHHHCCC.',
    '.LLCHYAYARHCLL.',
    '.CCCHHHHHHHCCC.',
    '....LL...LL....',
    '...HHH...HHH...'],
  kite: [
    '......Y......',
    '....AAYRR....',
    '..AAAAYRRRR..',
    'YYYYYYYYYYYYY',
    '.HHHHHYGGGGG.',
    '..HHHHYGGGG..',
    '...HHHYGGG...',
    '....HHYGG....',
    '.....HYG.....',
    '......Y......',
    '.....C.......',
    '....RCR......',
    '.....C.......',
    '......C......',
    '.....YCY.....'],
  gift: [
    '...YY.....YY...',
    '..Y..YY.YY..Y..',
    '...YYYAYAYYY...',
    'RRRRRRYYYRRRRRR',
    'RPRRRRYYYRRRRRP',
    'rrrrrrAAArrrrrr',
    '.RRRRRYYYRRRRr.',
    '.RPRRRYYYRRRRr.',
    '.RPRRRYYYRRRRr.',
    '.RRRRRYYYRRRRr.',
    '.rrrrrAAArrrrr.'],
  heart: [
    '.RRR...RRR.',
    'RWPPR.RRRRR',
    'RPRRRRRRRRR',
    'RRRRRRRRRRr',
    '.RRRRRRRRr.',
    '..RRRRRRr..',
    '...RRRRr...',
    '....RRr....',
    '.....r.....'],
  sleigh: [
    '...........rrr.........................',
    '..........rRRPrr.......................',
    '.........rRRRRRr....B..B..B............',
    '........WrRWWWWWW....B.BBB.............',
    '....AAAA.WWFFKFW......BB...............',
    '...ATTAT..WWFWFW......TTTTB............',
    '..ATTTTTTRRWWWW.......TKATTTKR.........',
    'YAATTTTTRRPRRRYWI.....TAAATT...........',
    'RYTTTTTRRPRRRr...BB..BrTB..............',
    'RYYYYYYYYYYYY..Y...TTTTrB..............',
    '.RRRRRRRRRRRRYA...BTTAATTB.............',
    '.rRRRRRRRRRRrY...BTBBBBB.BB............',
    '..rrrrrrrrrrA...B.B.....B..B...........',
    '...YY....YY....Y.......................',
    '.YYYYYYYYYYYYYY........................'].map(line => line.trimEnd().replace(/\.+$/, ''))
}

const colors = {
  empty: {R:'#3a4864', P:'#566684', W:'#7385a5', r:'#253551'},
  blue: {g:'#3543a3', G:'#5385ff', M:'#a2dbff', S:'#cf905e', F:'#b9674b', B:'#532e3f'},
  pink: {g:'#9e2857', G:'#ec5585', M:'#ff9caa', B:'#e48a30'},
}
function sprite(name, variant) {
  const rows = sprites[name] || sprites.gift
  const canvas = document.createElement('canvas')
  canvas.className = 'pixel ' + name
  canvas.width = Math.max(...rows.map(row => row.length))
  canvas.height = rows.length
  canvas.setAttribute('aria-hidden','true')
  const ctx = canvas.getContext('2d')
  rows.forEach((row, y) => [...row].forEach((key, x) => {
    if (key === '.') return
    ctx.fillStyle = colors[variant]?.[key] || palette[key]
    ctx.fillRect(x, y, 1, 1)
  }))
  return canvas
}

function toy(gift) {
  const match = /\b(train|art|ball|telescope|puzzle|skates?|bear|kite|kit|ukulele|car|robot)\b/i.exec(gift)
  const type = match?.[0].toLowerCase()
  return sprite(({telescope:'scope', ukulele:'uke', skates:'skate'})[type] || type || 'gift')
}

const icons = {
  gift:'M3 8h18v4H3zM5 12v9h14v-9M12 8v13M12 8C1 8 6 -2 10 4l2 4 2-4c4-6 9 4-2 4',
  mail:'M4 4.5h16a2 2 0 012 2v11a2 2 0 01-2 2H4a2 2 0 01-2-2v-11a2 2 0 012-2ZM3 6l9 7 9-7',
  external:'M6 18 18 6M7 6h11v11',
  expand:'M9 4H4v5m11-5h5v5M4 15v5h5m11-5v5h-5',
  shrink:'M4 9h5V4m11 5h-5V4M9 20v-5H4m11 5v-5h5',
  moon:'M21 13A9 9 0 1111 3a7 7 0 0010 10Z',
  map:'M2.5 5 9 2.5l6 3 6.5-2.5v16L15 21.5l-6-3L2.5 21zM9 3v15m6-12v15',
  terminal:'m4 5 7 7-7 7m9 0h8',
  play:'M6 4Q6 2 8 3l13 8q1.5 1 0 2L8 21Q6 22 6 20Z',
  pause:'M5 4h4v16H5zm10 0h4v16h-4z',
  reset:'M3 11a9 9 0 1 1 2.5 7M3 4v7h7',
  minus:'M5 12h14', plus:'M5 12h14M12 5v14', close:'M6 6l12 12M6 18 18 6',
  check:'m5 12 4 4L19 6',
  clock:'M21 12a9 9 0 11-18 0 9 9 0 0118 0M12 7v5l3 2',
  alert:'M12 4 2 21h20ZM12 10v4m0 3v.2',
  send:'M21 3 3 10l8 3 3 8zM11 13 21 3',
  cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3M2 15h3m14-6h3m-3 6h3',
  fingerprint:'M2 9C5-1 21 0 22 12M4 16q1-11 8-10 6 0 6 7l1 6M6 20q2-3 2-7c0-6 7-6 7 0l1 8m-6 1q2-5 2-9',
  search:'M18 10a7.5 7.5 0 11-15 0 7.5 7.5 0 0115 0Zm-2 6 5 5',
}
function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('aria-hidden','true')
  svg.classList.add('icon',name)
  const path = document.createElementNS(svg.namespaceURI,'path')
  path.setAttribute('d', icons[name])
  svg.append(path)
  return svg
}
document.querySelectorAll('[data-art]').forEach(el => el.append(sprite(el.dataset.art)))
document.querySelectorAll('[data-icon]').forEach(el => el.replaceWith(icon(el.dataset.icon)))
document.querySelector('link[rel=icon]').href = sprite('santa').toDataURL()

// A small two-tone bitmap wordmark keeps the dashboard usable offline.
function wordmark() {
  const glyphs = {
    E: [31,24,24,30,24,24,31], l: [6,6,6,6,6,6,3], f: [7,12,12,30,12,12,12],
    D: [30,27,27,27,27,27,30], i: [3,0,3,3,3,3,3], s: [0,0,15,24,14,3,30],
    p: [0,0,30,27,27,27,30,24,24], a: [0,0,14,3,15,27,15], t: [0,12,30,12,12,12,7],
    c: [0,0,15,24,24,24,15], h: [24,24,30,27,27,27,27], ' ': [0],
  }
  const label = document.getElementById('wordmark')
  if (!label) return
  const canvas = document.createElement('canvas')
  const letters = [...label.textContent].map(ch => glyphs[ch])
  const width = rows => rows.length === 1 ? 3 : Math.max(...rows).toString(2).length
  canvas.width = letters.reduce((x, rows) => x + width(rows) + 1, -1)
  canvas.height = 9
  canvas.className = 'pixel'
  canvas.setAttribute('aria-hidden', 'true')
  const ctx = canvas.getContext('2d')
  let x = 0
  for (const rows of letters) {
    const w = width(rows)
    rows.forEach((bits, y) => {
      ctx.fillStyle = y < 5 ? '#fffdf6' : '#d9e9ff'
      for (let i = 0; i < w; i++) {
        if (bits & (1 << (w-i-1))) ctx.fillRect(x+i, y, 1, 1)
      }
    })
    x += w+1
  }
  label.append(canvas)
}
wordmark()
