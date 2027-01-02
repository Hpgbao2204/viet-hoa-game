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

let S = null, tab = 'cheat', games = { running: [], installed: [] }, vh = { live: false, fonts: true }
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

/* ---- danh sách game ---- */
function drawGames() {
  const q = $('#search').value.toLowerCase(), has = g => g.name.toLowerCase().includes(q)
  const row = (g, note) => el('button', { type: 'button', className: 'game', title: g.path, 'aria-current': String(S?.game?.path === g.path), on: { click: () => choose(g) } }, el('span', {}, g.name), el('span', {}, note))
  const run = games.running.filter(has), all = games.installed.filter(g => has(g) && !run.some(r => r.path.toLowerCase() === g.path.toLowerCase()))
  $('#games').replaceChildren(...[el('h2', {}, 'Đang chạy'), ...(run.length ? run.map(g => row(g, '')) : [el('p', { className: 'soft small', style: { padding: '0 .5rem' } }, q ? 'Không có.' : 'Chưa thấy game nào đang mở.')]),
    all.length ? el('h2', {}, 'Đã cài') : '', ...all.map(g => row(g, g.from))])
}
async function reload() { const g = await api('games'); if (g) { games = g; drawGames() } }
async function choose(g) {
  openFile = fileRows = null; edits = {}; vh.live = false
  if (await api('open', { path: g.path, name: g.name, appid: g.appid || null, pid: g.pid || null }) === undefined) return
  if (tab === 'save') api('saves')
}
$('#search').oninput = drawGames
$('#pick').onclick = async () => { if (await api('pick')) reload() }
addEventListener('focus', reload)
setInterval(() => document.hasFocus() && reload(), 5000)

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
  if (S.task) { $('#scanbar').style.width = Math.max(4, S.task.progress * 100) + '%' }
  if (!g) return
  part('#title', [g.path, g.name], () => [el('h1', {}, g.name), el('p', { className: 'soft small' }, g.path + (g.engine ? `, ${g.engine}` : ''))])
  part('#status', [g.path, S.running, S.ready, S.blocked, S.task && S.task.name], () => {
    const [cls, text] = S.task ? ['on', S.task.name + '...'] : S.blocked ? ['no', S.blocked] : S.ready ? ['on', 'Đã nối với game'] : S.running ? ['', 'Đang nối...'] : ['', 'Game chưa mở']
    return [el('div', { className: 'live ' + cls }, el('i', { className: 'dot' }), el('span', {}, text)), !S.running && g.appid && btn('Chơi', () => api('play'), 'go')]
  })
  document.querySelectorAll('#tabs button').forEach(b => b.setAttribute('aria-selected', b.dataset.tab === tab))
  if (drawn.tab !== tab) { drawn.tab = tab; drawn['#panel'] = null; $('#panel').replaceChildren(); $('#panel').scrollTop = 0 }
  TABS[tab]()
}

/* ---- thẻ cheat ---- */
const need = () => !S.ready && el('p', { className: 'soft' }, S.blocked ? 'Không dùng được phần cheat với game này.' : 'Mở game rồi vào hẳn màn chơi, tool sẽ tự nối.')
const TABS = {
  cheat() {
    if (!$('#find')) { $('#panel').replaceChildren(el('div', { className: 'two' }, el('section', { id: 'find' }), el('div', { className: 'col' }, el('section', { id: 'items' }), el('section', { id: 'speed' }), el('section', { id: 'keys' })))); drawn['#find'] = drawn['#items'] = drawn['#speed'] = drawn['#keys'] = null }
    part('#find', [S.find, S.ready, S.blocked, !!S.task, findMode], drawFind)
    part('#items', [S.items.map(i => ({ ...i, value: 0 })), S.ready, !!S.task], drawItems)
    document.querySelectorAll('#items .num').forEach(e => { const it = S.items[e.dataset.n]; e.textContent = it.lost ? 'Mất dấu' : fmt(it.value) || '...'; e.classList.toggle('lost', it.lost) })
    part('#speed', [S.speed, S.ready], drawSpeed)
    part('#keys', 1, drawKeys)
  },
  save() { part('#panel', [S.saves, S.running, !!S.task, openFile, fileRows && fileRows.key], drawSave) },
  deep() { part('#panel', [S.items.map(i => i.name), S.codes, S.watching, S.hits, S.ready, S.running, S.game, !!S.task], drawDeep) },
  vh() {
    if (!$('#log')) { $('#panel').replaceChildren(...drawVh()); drawn['#log'] = null }
    document.querySelectorAll('.steps button').forEach(b => b.disabled = !!S.task || !!S.game.locked)
    part('#khoa', [S.game.path, S.game.locked], () => S.game.locked && el('p', {}, S.game.locked + ' Tool không phá khoá nên không Việt hoá được. Dò số, tốc độ và save vẫn dùng bình thường.'))
    part('#log', S.log, () => S.log.length ? S.log.join('\n') : 'Bấm Quét để xem game dùng engine gì, có sẵn tiếng Việt không.')
    if (drawn.logn !== S.log.length) { drawn.logn = S.log.length; $('#log').scrollTop = 1e9 }
  }
}

function drawFind() {
  const f = S.find, busy = !!S.task, started = f.count !== null || f.steps.length
  if (started) findMode = f.mode
  const mode = m => async () => { findMode = m; if (started) await api('reset', { mode: m }); draw() }
  const seg = el('div', { className: 'row', style: { gap: '1.5rem' } }, [['so', 'Game có hiện số'], ['tanggiam', 'Chỉ có thanh, không có số']].map(([m, t]) =>
    el('label', { className: 'tick' }, el('input', { type: 'radio', name: 'kieu', checked: findMode === m, on: { change: mode(m) } }), t)))
  const head = el('div', { className: 'row spread' }, el('h2', {}, 'Tìm số'), started ? btn('Dò lại từ đầu', () => api('reset'), 'quiet', { disabled: busy }) : null)
  if (!S.ready) return [head, need()]
  const out = [head, seg], ready = f.done && f.rows.length, again = []
  if (findMode === 'so') {
    if (ready) again.push(el('p', {}, 'Muốn lọc kỹ hơn thì cho số trong game đổi rồi dò tiếp.'))
    else out.push(el('p', {}, !f.steps.length ? 'Nhập số tiền hoặc máu đang hiện trong game. Ghi 3632 hay 3,632 đều được.'
      : 'Giờ vào game tiêu bớt hoặc kiếm thêm cho số đổi, rồi nhập số mới.'))
    const inp = el('input', { id: 'num', inputMode: 'decimal', autocomplete: 'off', placeholder: f.steps.length ? 'Số mới' : 'Số đang hiện', 'aria-label': 'Số đang hiện trong game', disabled: busy })
    const go = async () => { if (inp.value.trim()) { const r = await api('find', { value: inp.value }); if (r !== undefined) inp.value = '' } }
    inp.onkeydown = e => { if (e.key === 'Enter') go() }
    ;(ready ? again : out).push(el('div', { className: 'dial' }, inp, btn('Dò', go, ready ? '' : 'go', { disabled: busy })))
    if (f.steps.length) (ready ? again : out).push(el('p', { className: 'soft' }, 'Đã dò: ' + f.steps.map(plain).join(' → ')))
  } else {
    const c = (what, text) => btn(text, () => api('change', { what }), '', { disabled: busy })
    if (!f.steps.length) out.push(el('p', {}, 'Đứng yên trong game rồi chụp lần đầu. Sau đó để bị đánh hoặc hồi máu, và báo lại cho tool.'), btn('Chụp lần đầu', () => api('change', { what: 'chup' }), 'go', { disabled: busy, style: { 'justify-self': 'start' } }))
    else out.push(el('p', {}, 'So với lần trước, thanh đó thế nào? Xen kẽ các nút thì lọc nhanh hơn.'),
      el('div', { className: 'row' }, c('giam', 'Vừa giảm'), c('tang', 'Vừa tăng'), f.count !== null && c('dung_yen', 'Không đổi')))
  }
  if (f.count !== null) out.push(el('p', {}, ready ? 'Tìm ra rồi, còn ' : '', el('b', {}, fmt(ready ? f.rows.length : f.count)), ready ? ' ô khớp. Nhập số mày muốn rồi bấm Sửa.' : ' ô còn lại'))
  if (ready) {
    const only = findMode === 'tanggiam'
    const boxes = f.rows.map((r, i) => el('input', { type: 'checkbox', checked: only ? i === 0 : true }))
    const name = el('input', { id: 'nm', 'data-keep': 1, list: 'goi', placeholder: 'Đặt tên: Tiền, Máu...', maxLength: 24, className: 'grow' })
    const want = el('input', { id: 'want', 'data-keep': 1, inputMode: 'decimal', autocomplete: 'off', placeholder: 'Số mày muốn, ví dụ 30000', 'aria-label': 'Số muốn đổi thành', disabled: busy })
    const picks = () => boxes.flatMap((b, i) => b.checked ? [i] : [])
    const fix = async () => { if (want.value.trim()) await api('fix', { name: name.value, picks: picks(), value: want.value }) }
    want.onkeydown = e => { if (e.key === 'Enter') fix() }
    out.push(el('div', { className: 'dial' }, want, btn('Sửa', fix, 'go', { disabled: busy })),
      el('p', { className: 'soft' }, 'Sửa xong mà số trong game chưa nhảy thì mua, bán hoặc chuyển trang cho game vẽ lại. Không ăn thì bấm Dò lại từ đầu.'))
    out.push(...again)
    out.push(el('div', { className: 'cells', id: 'cells', 'data-scroll': 1 }, f.rows.map((r, i) => el('label', { className: 'cell' }, boxes[i], el('b', {}, fmt(r.value)),
      el('span', { className: 'soft small' }, ['Số nguyên', 'Số thập phân', 'Số thập phân'][r.kind] + (r.moved ? ', hay dời chỗ' : ', đứng yên một chỗ') + (r.sure ? '' : ', nhận dạng yếu'))))),
      el('div', { className: 'row' }, name, el('datalist', { id: 'goi' }, ['Tiền', 'Máu', 'Mana', 'Kinh nghiệm', 'Vàng', 'Gỗ', 'Đá quý'].map(x => el('option', { value: x }))),
        btn('Chỉ lưu, chưa sửa', () => api('keep', { name: name.value, picks: picks() }), '', { disabled: busy })))
  }
  return out
}

function drawItems() {
  const head = el('h2', {}, 'Số đã lưu'), busy = !!S.task
  if (!S.items.length) return [head, el('p', { className: 'soft' }, 'Chưa có. Tìm được số nào thì nó nằm ở đây để sửa, cộng thêm hoặc khoá. Lần sau mở game tool tự tìm lại.')]
  return [head, el('table', {}, el('thead', {}, el('tr', {}, ['Tên', 'Đang có', 'Đổi thành', 'Cộng thêm', 'Khoá', ''].map(t => el('th', {}, t)))),
    el('tbody', {}, S.items.map((it, n) => {
      const val = el('input', { id: 'val' + n, 'data-keep': 1, inputMode: 'decimal', autocomplete: 'off', 'aria-label': 'Số mới cho ' + it.name, placeholder: it.lost ? 'Số trong game' : '' })
      const go = async () => { if ((it.lost || val.value.trim()) && await api(it.lost ? 'again' : 'set', { n, value: val.value }) !== undefined) { const v = $('#val' + n); if (v) v.value = '' } }
      val.onkeydown = e => { if (e.key === 'Enter') go() }
      const step = el('input', { id: 'step' + n, value: plain(it.step), inputMode: 'decimal', 'aria-label': 'Mỗi lần cộng' })
      step.onchange = () => +step.value && api('step', { n, value: +step.value })
      const lock = el('select', { 'aria-label': 'Khoá ' + it.name, disabled: it.lost, on: { change: e => api('lock', { n, mode: e.target.value }) } },
        [['', 'Không'], ['giu', 'Giữ nguyên'], ['khong_giam', 'Chỉ cho tăng']].map(([v, t]) => el('option', { value: v, selected: (it.lock || '') === v }, t)))
      return el('tr', {}, el('td', {}, it.name), el('td', { className: 'num', 'data-n': n }), el('td', {}, el('div', { className: 'row', style: { 'flex-wrap': 'nowrap' } }, val, btn(it.lost ? 'Tìm lại' : 'Sửa', go, 'go', { disabled: busy }))),
        el('td', {}, el('div', { className: 'row', style: { 'flex-wrap': 'nowrap' } }, step, btn('Cộng', () => api('add', { n }), '', { disabled: busy || it.lost }))), el('td', {}, lock),
        el('td', {}, it.undo !== null && btn('Hoàn tác', () => api('undo', { n }), 'quiet', { disabled: busy, title: 'Trả về ' + fmt(it.undo) }), btn('Xoá', e => sure(e.target, () => api('forget', { n })), 'quiet')))
    })))]
}
function drawSpeed() {
  return [el('h2', {}, 'Tốc độ game'), el('div', { className: 'row' }, [.5, 1, 1.5, 2, 3, 5, 10].map(r => btn('x' + fmt(r), () => api('speed', { x: r }), Math.abs(S.speed - r) < .01 ? 'go' : '', { disabled: !S.ready })))]
}
function drawKeys() {
  const k = (a, t) => el('p', {}, el('kbd', {}, a), ' ' + t)
  return [el('h2', {}, 'Phím tắt khi đang chơi'), k('Ctrl F1 tới F6', 'cộng thêm cho số thứ 1 tới 6'), k('Ctrl Shift F1 tới F6', 'khoá hoặc mở khoá số đó'), k('Ctrl F9, F10, F11', 'chậm lại, nhanh lên, về bình thường')]
}
/* bấm lần đầu hỏi lại, bấm lần nữa mới làm */
function sure(b, fn) {
  if (b.dataset.sure) return fn()
  const t = b.textContent
  b.dataset.sure = 1; b.textContent = 'Bấm lần nữa để chắc'; b.classList.add('risk')
  setTimeout(() => { delete b.dataset.sure; b.textContent = t; b.classList.remove('risk') }, 2500)
}

/* ---- thẻ save ---- */
async function openSave(f, q = '') {
  const r = await api('read', { root: f.root, rel: f.rel, q })
  if (r === undefined) { openFile = fileRows = null } else { openFile = f; fileRows = { ...r, q, key: Math.random() } }
  draw()
}
function drawSave() {
  const s = S.saves, busy = !!S.task, stuck = !!S.running
  const left = el('section', { className: '' }, el('div', { className: 'row spread' }, el('h2', {}, 'File save'), btn('Tìm lại save', () => { openFile = fileRows = null; api('saves') }, 'quiet', { disabled: busy })),
    s.files.length ? el('div', { className: 'list', id: 'files', 'data-scroll': 1 }, s.files.map(f => el('button', { type: 'button', className: 'file', 'aria-pressed': String(openFile && openFile.rel === f.rel && openFile.root === f.root), on: { click: () => { edits = {}; openSave(f) } } },
      el('span', {}, f.rel), el('span', { className: 'soft small' }, ago(f.time)), el('span', { className: 'soft small' }, s.roots[f.root].label), el('span', { className: 'soft small' }, f.size > 1e6 ? fmt(f.size / 1e6) + ' MB' : Math.ceil(f.size / 1024) + ' KB'))))
      : el('p', { className: 'soft' }, busy ? 'Đang tìm...' : 'Chưa thấy save nào. Vào game chơi và lưu một lần, rồi bấm Tìm lại save.'))
  const note = el('input', { id: 'note', 'data-keep': 1, placeholder: 'Ghi chú, ví dụ: trước boss 3', className: 'grow', maxLength: 60 })
  const bk = el('section', { className: '' }, el('h2', {}, 'Bản sao lưu'), el('div', { className: 'row' }, note, btn('Sao lưu ngay', () => api('backup', { note: note.value }), 'go', { disabled: busy })),
    (s.backups || []).length > 0 && el('div', { className: 'list', id: 'baks', 'data-scroll': 1 }, (s.backups || []).map(b => el('div', { className: 'kv', style: { 'grid-template-columns': '1fr auto' } }, el('span', {}, new Date(b.time * 1000).toLocaleString('vi-VN'), el('br'), el('span', { className: 'soft' }, (b.note ? b.note + ', ' : '') + `${b.count} file`)),
      btn('Trả về bản này', e => sure(e.target, () => api('restore', { file: b.file })), '', { disabled: busy || stuck })))))
  let right
  if (!fileRows) right = el('section', { className: '' }, el('h2', {}, 'Sửa số trong save'), el('p', { className: 'soft' }, 'Chọn một file bên trái. Tool tự sao lưu trước khi ghi.'))
  else {
    const q = el('input', { id: 'q', type: 'search', placeholder: 'Tìm tên (gold, money) hoặc đúng con số', value: fileRows.q, className: 'grow' })
    q.onkeydown = e => { if (e.key === 'Enter') openSave(openFile, q.value) }
    right = el('section', { className: '' }, el('h2', {}, 'Sửa số trong save'), el('div', { className: 'row' }, q, btn('Tìm', () => openSave(openFile, q.value))),
      el('p', { className: 'soft small' }, `${fmt(fileRows.match)} chỗ sửa được` + (fileRows.match > fileRows.rows.length ? `, đang hiện ${fileRows.rows.length} chỗ đầu. Tìm để thu hẹp.` : '.')),
      el('div', { className: 'list', id: 'rows', 'data-scroll': 1 }, fileRows.rows.map(([i, name, v]) => {
        const inp = el('input', { value: edits[i] ?? v, className: i in edits ? 'new' : '', 'aria-label': name })
        inp.oninput = () => { inp.value === v ? delete edits[i] : edits[i] = inp.value; inp.classList.toggle('new', inp.value !== v); $('#ghi').disabled = busy || stuck || !Object.keys(edits).length }
        return el('label', { className: 'kv' }, el('span', {}, name), inp)
      })),
      stuck && el('p', { style: { color: 'var(--bad)' } }, 'Thoát game trước rồi mới ghi được, không thì game ghi đè lại.'),
      el('div', { className: 'row' }, btn('Ghi vào save', async () => { const f = openFile; if (await api('write', { root: f.root, rel: f.rel, changes: edits }) !== undefined) { edits = {}; const w = setInterval(() => { if (!S.task) { clearInterval(w); openSave(f, fileRows ? fileRows.q : '') } }, 300) } }, 'go', { id: 'ghi', disabled: busy || stuck || !Object.keys(edits).length })))
  }
  return [el('div', { className: 'two' }, el('div', { className: 'col' }, left, bk), right),
  s.roots.some(r => r.label === 'Steam Cloud') && el('p', { className: 'soft small' }, 'Game này lưu lên Steam Cloud. Nếu Steam hỏi chọn bản nào, chọn bản trên máy.')]
}

/* ---- thẻ nâng cao ---- */
function drawDeep() {
  const busy = !!S.task, g = S.game
  const sel = el('select', { id: 'which', 'aria-label': 'Số cần theo dõi' }, S.items.map((i, n) => el('option', { value: n }, i.name)))
  const code = el('section', { className: '' }, el('h2', {}, 'Tắt lệnh làm tụt số'),
    el('p', { className: 'soft' }, 'Tìm đúng đoạn code của game đang ghi vào một số, rồi tắt nó. Hợp khi khoá số không ăn. Đoạn code đó có thể dùng chung cho cả quái, nên thử xong nhớ bật lại nếu thấy lạ.'),
    !S.ready ? need() : !S.items.length ? el('p', {}, 'Tìm và lưu ít nhất một số ở thẻ Cheat trước đã.') :
      S.watching ? el('div', { className: 'row' }, el('p', {}, S.hits ? `Đã bắt được ${fmt(S.hits)} lần ghi.` : 'Đang rình. Vào game làm cho số đổi.'), btn('Dừng và xem', () => api('watch_stop'), 'go'))
        : el('div', { className: 'row' }, sel, btn('Theo dõi', () => api('watch', { n: +sel.value }), 'go', { disabled: busy }), el('span', { className: 'soft small' }, 'Lưu game trước cho chắc.')),
    S.codes.length ? el('div', { className: 'list' }, S.codes.map((c, i) => el('div', { className: 'kv', style: { 'grid-template-columns': '1fr auto' } }, el('span', {}, c.text, el('br'), el('span', { className: 'soft' }, `${fmt(c.count)} lần, ${c.home || 'code tạo lúc chạy'}`)), btn(c.off ? 'Bật lại' : 'Tắt lệnh', () => api('code', { i }), c.off ? 'go' : '')))) : null)
  const ue = el('section', { className: '' }, el('h2', {}, 'UnityExplorer'),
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
  const step = (t, d, w) => el('li', {}, btn(t, go(w), '', { title: d }))
  return [el('div', { id: 'khoa' }), el('ol', { className: 'steps' }, step('1. Quét', 'Xem engine, ngôn ngữ, font', 'quet'), step('2. Xuất chữ', 'Ra file để gửi Claude dịch', 'xuat'), step('3. Bỏ bản dịch vào', 'Mở thư mục da_dich', 'thu_muc'), step('4. Kiểm tra', 'Soát mã bị thiếu, thừa', 'kiemtra'), step('5. Cài vào game', 'Thoát game trước khi cài', 'cai')),
  el('div', { className: 'row' }, tick('fonts', 'Vá font thiếu dấu'), S.game.unity && tick('live', 'Dịch lúc game chạy (khi sửa file không được)'), el('span', { className: 'grow' }), btn('Gỡ bản Việt hoá', e => sure(e.target, go('go')), 'quiet')), el('div', { id: 'log', role: 'log' })]
}

document.querySelectorAll('#tabs button').forEach(b => b.onclick = () => { tab = b.dataset.tab; draw(); if (tab === 'save' && !S.saves.roots.length) api('saves') })
const es = new EventSource('/su-kien')
es.onmessage = e => {
  const was = S?.game?.path, first = !S
  S = JSON.parse(e.data)
  if (first || was !== S.game?.path) drawGames()
  draw()
}
es.onerror = () => { if (es.readyState === 2) toast('Tool đã tắt. Mở lại bằng run.bat.', true) }
reload()
