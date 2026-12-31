'use strict'
const $ = s => document.querySelector(s)
const el = (tag, props = {}, ...kids) => {
  const e = document.createElement(tag)
  for (const [k, v] of Object.entries(props)) {
    if (k === 'on') for (const [ev, f] of Object.entries(v)) e.addEventListener(ev, f)
    else if (k === 'style') for (const [p, x] of Object.entries(v)) e.style.setProperty(p, x)
    else if (k in e && k !== 'role' && k !== 'list') e[k] = v
    else if (v !== null && v !== false) e.setAttribute(k, v)
  }
  e.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false))
  return e
}
const btn = (text, fn, cls = '', extra = {}) => el('button', { className: 'btn ' + cls, type: 'button', on: { click: fn }, ...extra }, text)
const fmt = v => v === null || v === undefined ? '' : (Math.round(v * 100) / 100).toLocaleString('vi-VN', { useGrouping: Math.abs(v) >= 10000 })
const plain = v => v === null || v === undefined ? '' : String(Math.round(v * 100) / 100)
const ago = t => {
  const m = Math.max(0, (Date.now() / 1000 - t) / 60)
  return m < 1 ? 'vừa xong' : m < 60 ? `${m | 0} phút trước` : m < 1440 ? `${m / 60 | 0} giờ trước` : new Date(t * 1000).toLocaleDateString('vi-VN')
}

let S = null, tab = 'cheat', games = [], pickItem = 0, vh = { live: false, fonts: true }
let openFile = null, fileRows = null, edits = {}, lastToast = null, toastTimer, drawn = {}, findMode = 'so'

function toast(text, bad) {
  const t = $('#toast')
  t.textContent = text; t.className = bad ? 'bad' : ''; t.hidden = false
  clearTimeout(toastTimer); toastTimer = setTimeout(() => t.hidden = true, bad ? 9000 : 5000)
}
$('#toast').onclick = e => e.target.hidden = true
async function api(name, args = {}) {
  let r
  try { r = await (await fetch('/api/' + name, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(args) })).json() }
  catch { toast('Tool đã tắt. Mở lại bằng run.bat.', true); return undefined }
  if (r.loi) { toast(r.loi, true); return undefined }
  return r.ok ?? null
}

/* ---- thư viện ---- */
const hue = s => [...s].reduce((a, c) => (a * 31 + c.codePointAt(0)) % 360, 7)
function drawGames() {
  const q = $('#search').value.toLowerCase()
  $('#games').replaceChildren(...games.filter(g => g.name.toLowerCase().includes(q)).map(g => el('button', {
    className: 'game', role: 'option', title: g.name, 'aria-selected': String(S?.game?.path === g.path), on: { click: () => choose(g) }
  }, g.cover ? el('img', { className: 'cover', src: `/anh/${g.appid}/bia`, alt: '' })
    : el('div', { className: 'cover', style: { '--gh': hue(g.name) } }, g.name[0]), el('span', {}, g.name))))
  if (!S?.game) $('#shelf').replaceChildren(...games.slice(0, 12).map(g => el('button', { type: 'button', className: 'box', title: g.name, on: { click: () => choose(g) } },
    g.cover ? el('img', { src: `/anh/${g.appid}/bia`, alt: g.name }) : el('div', { style: { '--gh': hue(g.name) } }, g.name))))
}
async function choose(g) {
  openFile = fileRows = null; edits = {}; pickItem = 0; vh.live = false
  if (await api('open', { path: g.path, name: g.name, appid: g.appid }) === undefined) return
  paint(g)
  if (tab === 'save') api('saves')
}
/* lấy màu nổi nhất trong bìa game làm màu nhấn cho cả tool */
function paint(g) {
  const set = (h, c) => { const r = document.documentElement.style, red = c > .1 && (h < 45 || h > 330); r.setProperty('--h', h); r.setProperty('--c', red ? .17 : c); r.setProperty('--l', red ? .74 : .83) }
  if (!g.cover) return set(hue(g.name), .13)
  const i = new Image()
  i.onload = () => {
    const c = document.createElement('canvas'); c.width = 40; c.height = 60
    const x = c.getContext('2d'); x.drawImage(i, 0, 0, 40, 60)
    const d = x.getImageData(0, 0, 40, 60).data, bins = new Float64Array(24)
    for (let k = 0; k < d.length; k += 4) {
      const [r, gg, b] = [d[k] / 255, d[k + 1] / 255, d[k + 2] / 255]
      const l = (v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4), [R, G, B] = [l(r), l(gg), l(b)]
      const L = Math.cbrt(.4122 * R + .5363 * G + .0515 * B), M = Math.cbrt(.2119 * R + .6807 * G + .1074 * B), Z = Math.cbrt(.0883 * R + .2817 * G + .6300 * B)
      const a = 1.9780 * L - 2.4286 * M + .4506 * Z, bb = .0259 * L + .7828 * M - .8087 * Z
      const ch = Math.hypot(a, bb), li = .2105 * L + .7936 * M - .0041 * Z
      if (ch > .06 && li > .3) bins[Math.floor(((Math.atan2(bb, a) * 180 / Math.PI + 360) % 360) / 15)] += ch * ch
    }
    const top = bins.reduce((m, v, n) => v > bins[m] ? n : m, 0)
    bins[top] > .5 ? set(top * 15 + 7, .15) : set(hue(g.name), .06)
  }
  i.src = `/anh/${g.appid}/bia`
}
$('#search').oninput = drawGames
$('#pick').onclick = async () => {
  const p = await api('pick')
  if (p) { games = await api('games') || games; drawGames(); const g = games.find(x => x.path === p); if (g) choose(g) }
}

/* ---- vẽ lại chỉ khi phần đó đổi, để không mất chữ đang gõ ---- */
function part(id, key, fn) {
  const k = JSON.stringify(key)
  if (drawn[id] === k) return
  drawn[id] = k
  const box = $(id), act = document.activeElement
  const keep = act && box.contains(act) && act.id ? [act.id, act.value, act.selectionStart] : null
  const typed = [...box.querySelectorAll('input[data-keep]')].map(i => [i.id, i.value])
  const tops = [...box.querySelectorAll('[data-scroll]')].map(i => [i.id, i.scrollTop])
  box.replaceChildren(...[fn()].flat().filter(Boolean))
  for (const [i, v] of typed) { const n = i && document.getElementById(i); if (n && !n.dataset.fresh) n.value = v }
  for (const [i, v] of tops) { const n = document.getElementById(i); if (n) n.scrollTop = v }
  if (keep) { const n = document.getElementById(keep[0]); if (n) { n.focus(); try { n.setSelectionRange(keep[2], keep[2]) } catch { } } }
}

function draw() {
  if (!S) return
  const g = S.game
  $('#welcome').hidden = !!g; $('#stage').hidden = !g
  if (S.toast && S.toast.id !== lastToast) { lastToast = S.toast.id; toast(S.toast.text, S.toast.bad) }
  $('#scan').hidden = !S.task
  if (S.task) { $('#scanbar').style.width = Math.max(4, S.task.progress * 100) + '%'; $('#scantext').textContent = S.task.name }
  if (!g) return
  part('#title', g.path, () => g.logo ? el('img', { src: `/anh/${g.appid}/logo`, alt: g.name }) : el('h1', {}, g.name))
  const bd = $('#backdrop')
  if (bd.dataset.of !== g.path) { bd.dataset.of = g.path; bd.style.backgroundImage = g.hero ? `url(/anh/${g.appid}/nen)` : ''; bd.classList.toggle('on', g.hero) }
  part('#status', [g.path, S.running, S.ready, S.blocked], () => {
    const [cls, text] = S.blocked ? ['no', S.blocked] : S.ready ? ['on', 'Đã nối với game'] : S.running ? ['', 'Đang nối...'] : ['', 'Game chưa mở']
    return [el('div', { className: 'live ' + cls }, el('i', { className: 'dot' }), el('span', {}, text)), !S.running && g.appid && btn('Chơi', () => api('play'), 'go')]
  })
  document.querySelectorAll('#tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === tab))
  if (drawn.tab !== tab) { drawn.tab = tab; drawn['#panel'] = null; $('#panel').replaceChildren(); $('#panel').scrollTop = 0 }
  pickItem = Math.min(pickItem, Math.max(0, S.items.length - 1))
  TABS[tab]()
  drawBelt()
}

/* ---- thẻ cheat ---- */
const need = () => !S.ready && el('p', { className: 'soft' }, S.blocked ? 'Không dùng được phần cheat với game này.' : 'Mở game rồi vào hẳn màn chơi, tool sẽ tự nối.')
const TABS = {
  cheat() {
    const it = S.items[pickItem]
    if (!$('#find')) { $('#panel').replaceChildren(el('div', { className: 'two' }, el('section', { className: 'plate', id: 'find' }), el('section', { className: 'plate', id: 'item' }))); drawn['#find'] = drawn['#item'] = null }
    part('#find', [S.find, S.ready, S.blocked, !!S.task, findMode], drawFind)
    part('#item', [it && { ...it, value: null }, pickItem, S.ready, !!S.task], () => drawItem(it))
    const v = $('#itemvalue')
    if (v && it) { v.textContent = it.lost ? 'Mất dấu' : fmt(it.value) || '...'; v.classList.toggle('lost', it.lost) }
  },
  save() { part('#panel', [S.saves, S.running, !!S.task, openFile, fileRows && fileRows.key], drawSave) },
  deep() { part('#panel', [S.items.map(i => i.name), S.codes, S.watching, S.hits, S.ready, S.running, S.game, !!S.task], drawDeep) },
  vh() {
    if (!$('#log')) { $('#panel').replaceChildren(...drawVh()); drawn['#log'] = null }
    document.querySelectorAll('.steps button').forEach(b => b.disabled = !!S.task)
    part('#log', S.log, () => S.log.length ? S.log.join('\n') : 'Bấm Quét để xem game dùng engine gì, có sẵn tiếng Việt không.')
    if (drawn.logn !== S.log.length) { drawn.logn = S.log.length; $('#log').scrollTop = 1e9 }
  }
}

function drawFind() {
  const f = S.find, busy = !!S.task, started = f.count !== null || f.steps.length
  if (started) findMode = f.mode
  const mode = m => async () => { findMode = m; if (started) await api('reset', { mode: m }); draw() }
  const seg = el('div', { className: 'seg' },
    el('button', { type: 'button', 'aria-pressed': String(findMode === 'so'), on: { click: mode('so') } }, 'Game có hiện số'),
    el('button', { type: 'button', 'aria-pressed': String(findMode === 'tanggiam'), on: { click: mode('tanggiam') } }, 'Chỉ có thanh, không có số'))
  const head = el('div', { className: 'row spread' }, el('h2', {}, 'Tìm món mới'), started ? btn('Dò lại từ đầu', () => api('reset'), 'quiet', { disabled: busy }) : null)
  if (!S.ready) return [head, need()]
  const out = [head, seg]
  if (findMode === 'so') {
    out.push(el('p', {}, !f.steps.length ? 'Nhập đúng số tiền hoặc máu đang hiện trong game.'
      : f.done ? 'Còn ít ô rồi. Cất vào thanh đồ để sửa, hoặc dò thêm một lần cho chắc.'
        : 'Giờ vào game tiêu bớt hoặc kiếm thêm cho số đổi, rồi nhập số mới.'))
    const inp = el('input', { id: 'num', inputMode: 'decimal', autocomplete: 'off', placeholder: f.steps.length ? 'Số mới' : 'Số đang hiện', 'aria-label': 'Số đang hiện trong game', disabled: busy })
    const go = async () => { if (inp.value.trim()) { const r = await api('find', { value: inp.value }); if (r !== undefined) inp.value = '' } }
    inp.onkeydown = e => { if (e.key === 'Enter') go() }
    out.push(el('div', { className: 'dial' }, inp, btn('Dò', go, 'go', { disabled: busy })))
    if (f.steps.length) out.push(el('div', { className: 'trail' }, el('span', { className: 'soft' }, 'Đã dò'), f.steps.map(v => el('b', {}, fmt(v)))))
  } else {
    const c = (what, text) => btn(text, () => api('change', { what }), '', { disabled: busy })
    if (!f.steps.length) out.push(el('p', {}, 'Đứng yên trong game rồi chụp lần đầu. Sau đó để bị đánh hoặc hồi máu, và báo lại cho tool.'), btn('Chụp lần đầu', () => api('change', { what: 'chup' }), 'go', { disabled: busy, style: { 'justify-self': 'start' } }))
    else out.push(el('p', {}, 'So với lần trước, thanh đó thế nào? Xen kẽ các nút thì lọc nhanh hơn.'),
      el('div', { className: 'moves' }, c('giam', 'Vừa giảm'), c('tang', 'Vừa tăng'), f.count === null ? el('span') : c('dung_yen', 'Không đổi')))
  }
  if (f.count !== null) out.push(el('div', { className: 'left' }, el('big', {}, fmt(f.count)), 'ô còn lại'))
  if (f.done && f.rows.length) {
    const only = findMode === 'tanggiam'
    const boxes = f.rows.map((r, i) => el('input', { type: 'checkbox', checked: only ? i === 0 : true }))
    const name = el('input', { id: 'nm', 'data-keep': 1, list: 'goi', placeholder: 'Đặt tên: Tiền, Máu...', maxLength: 24, className: 'grow' })
    out.push(el('div', { className: 'cells', id: 'cells', 'data-scroll': 1 }, f.rows.map((r, i) => el('label', { className: 'cell' }, boxes[i], el('b', {}, fmt(r.value)),
      el('span', { className: 'soft small' }, ['Số nguyên', 'Số thập phân', 'Số thập phân'][r.kind] + (r.moved ? ', hay dời chỗ' : ', đứng yên một chỗ') + (r.sure ? '' : ', nhận dạng yếu'))))),
      el('div', { className: 'row' }, name, el('datalist', { id: 'goi' }, ['Tiền', 'Máu', 'Mana', 'Kinh nghiệm', 'Vàng', 'Gỗ', 'Đá quý'].map(x => el('option', { value: x }))),
        btn('Cất vào thanh đồ', async () => { const n = await api('keep', { name: name.value, picks: boxes.flatMap((b, i) => b.checked ? [i] : []) }); if (n !== undefined) pickItem = n }, 'go', { disabled: busy })))
  }
  return out
}

function drawItem(it) {
  const busy = !!S.task
  if (!it) return [el('h2', {}, 'Thanh đồ đang trống'), el('p', { className: 'soft' }, 'Mỗi món tìm được sẽ vào một ô ở dưới. Đang chơi vẫn bấm phím tắt được, khỏi chuyển cửa sổ.'),
  el('p', {}, el('kbd', {}, 'Ctrl F1'), ' cộng thêm món ở ô đầu, ', el('kbd', {}, 'Ctrl Shift F1'), ' khoá món đó lại. Các ô sau là F2 tới F6.')]
  const n = pickItem
  const val = el('input', { id: 'setv', 'data-keep': 1, inputMode: 'decimal', autocomplete: 'off', placeholder: it.lost ? 'Số đang hiện trong game' : 'Số muốn có', className: 'grow' })
  const go = async () => { if (val.value.trim() && await api(it.lost ? 'again' : 'set', { n, value: val.value }) !== undefined) val.value = '' }
  val.onkeydown = e => { if (e.key === 'Enter') go() }
  const out = [el('div', { className: 'row spread' }, el('h2', {}, it.name), btn('Bỏ món này', e => sure(e.target, () => api('forget', { n })), 'quiet')), el('div', { className: 'big', id: 'itemvalue' })]
  if (it.lost) out.push(el('p', {}, 'Vào hẳn màn chơi rồi tìm lại. Không ra thì nhập số đang hiện trong game.'),
    el('div', { className: 'row' }, val, btn('Tìm lại', () => api('again', { n, value: val.value }), 'go', { disabled: busy })))
  else {
    const step = el('input', { value: plain(it.step), inputMode: 'decimal', id: 'step', style: { width: '7rem' }, 'aria-label': 'Mỗi lần cộng thêm' })
    step.onchange = () => +step.value && api('step', { n, value: +step.value })
    const lock = (m, t) => el('button', { type: 'button', 'aria-pressed': String((it.lock || '') === m), on: { click: () => api('lock', { n, mode: m }) } }, t)
    out.push(el('div', { className: 'row' }, val, btn('Sửa', go, 'go', { disabled: busy })),
      el('div', { className: 'row' }, el('span', {}, 'Mỗi lần cộng'), step, btn('Cộng ngay', () => api('add', { n }), '', { disabled: busy }), it.undo !== null && btn(`Trả về ${fmt(it.undo)}`, () => api('undo', { n }), 'quiet', { disabled: busy })),
      el('div', { className: 'field' }, el('span', {}, 'Khoá số'), el('div', { className: 'seg' }, lock('', 'Tắt'), lock('giu', 'Giữ nguyên'), lock('khong_giam', 'Chỉ cho tăng'))),
      el('p', { className: 'soft small' }, `Đang sửa cùng lúc ${it.copies} bản trong RAM.` + (it.lock ? ` Khoá ở ${fmt(it.target)}.` : '')))
  }
  return out
}
/* bấm lần đầu hỏi lại, bấm lần nữa mới làm */
function sure(b, fn) {
  if (b.dataset.sure) return fn()
  const t = b.textContent
  b.dataset.sure = 1; b.textContent = 'Bấm lần nữa để chắc'; b.classList.add('risk')
  setTimeout(() => { delete b.dataset.sure; b.textContent = t; b.classList.remove('risk') }, 2500)
}

/* ---- thanh đồ ---- */
const LOCK = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2"><path d="M4.5 7V5a3.5 3.5 0 0 1 7 0v2"/><path d="M2.5 7h11v7h-11z" fill="currentColor"/></svg>'
const RATES = [.5, 1, 1.5, 2, 3, 5, 10]
function drawBelt() {
  part('#slots', [S.items.map(i => [i.name, i.lock, i.lost]), pickItem, S.ready], () => Array.from({ length: Math.max(6, S.items.length) }, (_, n) => {
    const it = S.items[n], key = n < 6 ? el('kbd', {}, `Ctrl F${n + 1}`) : null
    if (!it) return el('div', { className: 'slot empty' }, key)
    const b = el('button', { type: 'button', className: 'slot' + (it.lock ? ' locked' : '') + (it.lost ? ' lost' : ''), title: it.name, 'aria-pressed': String(n === pickItem), on: { click: () => { pickItem = n; tab = 'cheat'; draw() } } },
      key || el('span'), el('div', {}, el('div', { className: 'nm' }, it.name), el('div', { className: 'vl', 'data-n': n })))
    if (it.lock) { const i = el('span', { className: 'pad' }); i.innerHTML = LOCK; b.append(i) }
    return b
  }))
  document.querySelectorAll('#slots .vl').forEach(e => {
    const it = S.items[e.dataset.n], t = it.lost ? 'Mất dấu' : fmt(it.value) || '...'
    if (e.textContent !== t) { const had = e.textContent; e.textContent = t; if (had && !it.lost) { e.classList.remove('bump'); void e.offsetWidth; e.classList.add('bump') } }
  })
  part('#speed', [S.speed, S.ready], () => [
    el('div', { className: 'row spread' }, el('span', { className: 'soft small' }, 'Tốc độ game'), el('span', { className: 'now' }, `${fmt(S.speed)} lần`)),
    el('div', { className: 'pips' }, RATES.map((r, i) => el('button', { type: 'button', className: S.speed >= r - .01 ? 'on' : '', style: { '--i': i }, title: `${fmt(r)} lần`, 'aria-label': `Tốc độ ${fmt(r)} lần`, disabled: !S.ready, on: { click: () => api('speed', { x: r }) } }))),
    el('div', { className: 'row small', style: { gap: '.4rem' } }, el('kbd', {}, 'Ctrl F9'), 'chậm', el('kbd', {}, 'F10'), 'nhanh', el('kbd', {}, 'F11'), 'thường')])
}

/* ---- thẻ save ---- */
async function openSave(f, q = '') {
  const r = await api('read', { root: f.root, rel: f.rel, q })
  if (r === undefined) { openFile = fileRows = null } else { openFile = f; fileRows = { ...r, q, key: Math.random() } }
  draw()
}
function drawSave() {
  const s = S.saves, busy = !!S.task, stuck = !!S.running
  const left = el('section', { className: 'plate' }, el('div', { className: 'row spread' }, el('h2', {}, 'File save'), btn('Tìm lại save', () => { openFile = fileRows = null; api('saves') }, 'quiet', { disabled: busy })),
    s.files.length ? el('div', { className: 'list', id: 'files', 'data-scroll': 1 }, s.files.map(f => el('button', { type: 'button', className: 'file', 'aria-pressed': String(openFile && openFile.rel === f.rel && openFile.root === f.root), on: { click: () => { edits = {}; openSave(f) } } },
      el('span', {}, f.rel), el('span', { className: 'soft small' }, ago(f.time)), el('span', { className: 'soft small' }, s.roots[f.root].label), el('span', { className: 'soft small' }, f.size > 1e6 ? fmt(f.size / 1e6) + ' MB' : Math.ceil(f.size / 1024) + ' KB'))))
      : el('p', { className: 'soft' }, busy ? 'Đang tìm...' : 'Chưa thấy save nào. Vào game chơi và lưu một lần, rồi bấm Tìm lại save.'))
  const note = el('input', { id: 'note', 'data-keep': 1, placeholder: 'Ghi chú, ví dụ: trước boss 3', className: 'grow', maxLength: 60 })
  const bk = el('section', { className: 'plate' }, el('h2', {}, 'Bản sao lưu'), el('div', { className: 'row' }, note, btn('Sao lưu ngay', () => api('backup', { note: note.value }), 'go', { disabled: busy })),
    el('div', { className: 'list', id: 'baks', 'data-scroll': 1 }, (s.backups || []).map(b => el('div', { className: 'kv', style: { 'grid-template-columns': '1fr auto' } }, el('span', {}, new Date(b.time * 1000).toLocaleString('vi-VN'), el('br'), el('span', { className: 'soft' }, (b.note ? b.note + ', ' : '') + `${b.count} file`)),
      btn('Trả về bản này', e => sure(e.target, () => api('restore', { file: b.file })), '', { disabled: busy || stuck })))))
  let right
  if (!fileRows) right = el('section', { className: 'plate' }, el('h2', {}, 'Sửa số trong save'), el('p', { className: 'soft' }, 'Chọn một file bên trái. Tool tự sao lưu trước khi ghi.'))
  else {
    const q = el('input', { id: 'q', type: 'search', placeholder: 'Tìm tên (gold, money) hoặc đúng con số', value: fileRows.q, className: 'grow' })
    q.onkeydown = e => { if (e.key === 'Enter') openSave(openFile, q.value) }
    right = el('section', { className: 'plate' }, el('h2', {}, 'Sửa số trong save'), el('div', { className: 'row' }, q, btn('Tìm', () => openSave(openFile, q.value))),
      el('p', { className: 'soft small' }, `${fmt(fileRows.match)} chỗ sửa được` + (fileRows.match > fileRows.rows.length ? `, đang hiện ${fileRows.rows.length} chỗ đầu. Tìm để thu hẹp.` : '.')),
      el('div', { className: 'list', id: 'rows', 'data-scroll': 1 }, fileRows.rows.map(([i, name, v]) => {
        const inp = el('input', { value: edits[i] ?? v, className: i in edits ? 'new' : '', 'aria-label': name })
        inp.oninput = () => { inp.value === v ? delete edits[i] : edits[i] = inp.value; inp.classList.toggle('new', inp.value !== v); $('#ghi').disabled = busy || stuck || !Object.keys(edits).length }
        return el('label', { className: 'kv' }, el('span', {}, name), inp)
      })),
      stuck && el('p', { style: { color: 'var(--warn)' } }, 'Thoát game trước rồi mới ghi được, không thì game ghi đè lại.'),
      el('div', { className: 'row' }, btn('Ghi vào save', async () => { const f = openFile; if (await api('write', { root: f.root, rel: f.rel, changes: edits }) !== undefined) { edits = {}; const w = setInterval(() => { if (!S.task) { clearInterval(w); openSave(f, fileRows ? fileRows.q : '') } }, 300) } }, 'go', { id: 'ghi', disabled: busy || stuck || !Object.keys(edits).length })))
  }
  return [el('div', { className: 'two' }, el('div', { style: { display: 'grid', gap: '1.4rem' } }, left, bk), right),
  s.roots.some(r => r.label === 'Steam Cloud') && el('p', { className: 'soft small' }, 'Game này lưu lên Steam Cloud. Nếu Steam hỏi chọn bản nào, chọn bản trên máy.')]
}

/* ---- thẻ nâng cao ---- */
function drawDeep() {
  const busy = !!S.task, g = S.game
  const sel = el('select', { id: 'which', 'aria-label': 'Món cần theo dõi' }, S.items.map((i, n) => el('option', { value: n, selected: n === pickItem }, i.name)))
  const code = el('section', { className: 'plate' }, el('h2', {}, 'Tắt lệnh làm tụt số'),
    el('p', { className: 'soft' }, 'Tìm đúng đoạn code của game đang ghi vào một món, rồi tắt nó. Hợp khi khoá số không ăn. Đoạn code đó có thể dùng chung cho cả quái, nên thử xong nhớ bật lại nếu thấy lạ.'),
    !S.ready ? need() : !S.items.length ? el('p', {}, 'Tìm và cất ít nhất một món ở thẻ Cheat trước đã.') :
      S.watching ? el('div', { className: 'row' }, el('p', {}, S.hits ? `Đã bắt được ${fmt(S.hits)} lần ghi.` : 'Đang rình. Vào game làm cho số đổi.'), btn('Dừng và xem', () => api('watch_stop'), 'go'))
        : el('div', { className: 'row' }, sel, btn('Theo dõi', () => api('watch', { n: +sel.value }), 'go', { disabled: busy }), el('span', { className: 'soft small' }, 'Lưu game trước cho chắc.')),
    S.codes.length ? el('div', { className: 'list' }, S.codes.map((c, i) => el('div', { className: 'kv', style: { 'grid-template-columns': '1fr auto' } }, el('span', {}, c.text, el('br'), el('span', { className: 'soft' }, `${fmt(c.count)} lần, ${c.home || 'code tạo lúc chạy'}`)), btn(c.off ? 'Bật lại' : 'Tắt lệnh', () => api('code', { i }), c.off ? 'go' : '')))) : null)
  const ue = el('section', { className: 'plate' }, el('h2', {}, 'UnityExplorer'),
    el('p', { className: 'soft' }, 'Bảng xem và sửa mọi thứ ngay trong game Unity: nhân vật, chỉ số, bật tắt đồ vật. Mở game rồi bấm F7.'),
    !g.unity ? el('p', {}, 'Game này không phải Unity.') : g.explorer ? el('div', { className: 'row' }, el('span', {}, 'Đang gắn trong game.'), btn('Gỡ', () => api('explorer', { on: false }), '', { disabled: busy || !!S.running }))
      : btn('Gắn vào game', () => api('explorer', { on: true }), 'go', { disabled: busy || !!S.running, style: { 'justify-self': 'start' } }),
    g.unity && S.running ? el('p', { className: 'small soft' }, 'Thoát game mới gắn hoặc gỡ được.') : null)
  return el('div', { className: 'two' }, code, ue)
}

/* ---- thẻ việt hoá ---- */
function drawVh() {
  const go = what => () => api('vh', { what, ...vh })
  const tick = (k, t) => { const c = el('input', { type: 'checkbox', checked: vh[k] }); c.onchange = () => vh[k] = c.checked; return el('label', { className: 'tick' }, c, t) }
  const step = (t, d, w) => el('li', {}, el('button', { type: 'button', on: { click: go(w) } }, el('b', {}, t), el('span', {}, d)))
  return [el('ol', { className: 'steps' }, step('1. Quét', 'Xem engine, ngôn ngữ, font', 'quet'), step('2. Xuất chữ', 'Ra file để gửi Claude dịch', 'xuat'), step('3. Bỏ bản dịch vào', 'Mở thư mục da_dich', 'thu_muc'), step('4. Kiểm tra', 'Soát mã bị thiếu, thừa', 'kiemtra'), step('5. Cài vào game', 'Thoát game trước khi cài', 'cai')),
  el('div', { className: 'row' }, tick('fonts', 'Vá font thiếu dấu'), S.game.unity && tick('live', 'Dịch lúc game chạy (khi sửa file không được)'), el('span', { className: 'grow' }), btn('Gỡ bản Việt hoá', e => sure(e.target, go('go')), 'quiet')), el('div', { id: 'log', role: 'log' })]
}

document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => { tab = b.dataset.tab; draw(); if (tab === 'save' && !S.saves.roots.length) api('saves') })
const es = new EventSource('/su-kien')
es.onmessage = e => {
  const was = S?.game?.path, first = !S
  S = JSON.parse(e.data)
  if (first || was !== S.game?.path) { drawGames(); if (first && S.game) paint({ ...S.game, cover: S.game.hero }) }
  draw()
}
es.onerror = () => { if (es.readyState === 2) toast('Tool đã tắt. Mở lại bằng run.bat.', true) }
api('games').then(g => { games = g || []; drawGames() })
