<template>
  <div class="game-container">
    <div class="game-layout">
      <section class="panel board-panel">
        <!-- 状态栏：剩余雷数 / 用时 / 最佳 -->
        <div class="hud">
          <div class="hud-item">🚩 {{ remaining }}</div>
          <div class="hud-item">⏱ {{ time }}s</div>
          <div class="hud-item">🏆 {{ bestText }}</div>
        </div>

        <!-- 控制栏：难度 / 插旗模式 / 重开 -->
        <div class="controls">
          <div class="levels">
            <button
              v-for="(lvl, key) in LEVELS"
              :key="key"
              class="level-btn"
              :class="{ active: level === key }"
              @click="changeLevel(key)"
            >
              {{ lvl.label }}
            </button>
          </div>
          <button class="mode-btn" :class="{ flag: mode === 'flag' }" @click="toggleMode">
            {{ mode === 'flag' ? '🚩 插旗' : '⛏ 挖掘' }}
          </button>
          <button class="hint-btn" @click="showHint">💡 提示</button>
          <button class="restart-btn" @click="newGame">🔄 重开</button>
        </div>

        <p v-if="notice" class="notice">{{ notice }}</p>

        <!-- 棋盘 -->
        <div class="board" :style="boardStyle">
          <template v-for="(row, r) in board" :key="r">
            <button
              v-for="(cell, c) in row"
              :key="r + '-' + c"
              class="cell"
              :class="{
                open: cell.revealed,
                exploded: cell.exploded,
                flagged: cell.flagged
              }"
              @click="onCellClick(r, c)"
              @contextmenu.prevent="onRightClick(r, c)"
              @touchstart="onTouchStart($event, r, c)"
              @touchend="onTouchEnd"
            >
              <span v-if="cell.revealed && cell.mine">💣</span>
              <span v-else-if="cell.flagged">🚩</span>
              <span v-else-if="cell.revealed && cell.adjacent" :class="'n' + cell.adjacent">{{ cell.adjacent }}</span>
            </button>
          </template>
        </div>

        <!-- 胜负提示 -->
        <div v-if="status === 'win' || status === 'over'" class="result" :class="status">
          <span>{{ status === 'win' ? '🎉 恭喜扫雷成功！' : '💥 踩到雷了' }}</span>
          <em>用时 {{ time }} 秒</em>
        </div>

        <p class="tips">点按翻开 · 右键 / 长按插旗 · 也可切到插旗模式点按标旗</p>
      </section>

      <section class="panel rank-panel">
        <h2 class="rank-title">🏆 排行榜</h2>
        <div v-if="me" class="me-row">
          <img
            class="rank-avatar"
            :src="authState.user?.avatar || DEFAULT_AVATAR"
            alt="我的头像"
            @error="onAvatarError"
          />
          <span>我的名次 <b>#{{ me.rank }}</b> · 最佳 <b>{{ me.best }}s</b> · 共对局 {{ me.plays }} 次</span>
        </div>
        <ol v-if="leaderboard.length" class="rank-list">
          <li
            v-for="(item, i) in leaderboard"
            :key="item.username"
            :class="{ mine: item.username === authState.user?.username }"
          >
            <span class="rank-no">{{ i + 1 }}</span>
            <img
              class="rank-avatar"
              :src="item.avatar || DEFAULT_AVATAR"
              alt="头像"
              @error="onAvatarError"
            />
            <span class="rank-name">{{ item.nickname || item.username }}</span>
            <span class="rank-score">{{ item.best_score }}s</span>
          </li>
        </ol>
        <p v-else class="rank-empty">暂无成绩，快来拿下首名</p>
      </section>
    </div>

    <router-link to="/game" class="back-btn">🎮 返回游戏大厅</router-link>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { request } from '../api/request'
import { useAuth } from '../composables/useAuth'

const { state: authState } = useAuth()

const DEFAULT_AVATAR = '/default-avatar.svg'

function onAvatarError(e) {
  e.target.src = DEFAULT_AVATAR
}

// 三档难度：行列数、雷数、单格尺寸(px)
const LEVELS = {
  easy: { rows: 9, cols: 9, mines: 10, label: '初级', cell: 40 },
  medium: { rows: 16, cols: 16, mines: 40, label: '中级', cell: 34 },
  hard: { rows: 16, cols: 24, mines: 70, label: '高级', cell: 29 }
}

const level = ref('easy')
const board = ref([])
// ready 待首点 / play 进行中 / win 胜利 / over 踩雷失败
const status = ref('ready')
const time = ref(0)
const mode = ref('reveal') // reveal 挖掘 | flag 插旗
const flagCount = ref(0)
// 顶部一行小提示，几秒后自动消失
const notice = ref('')

const leaderboard = ref([])
const me = ref(null)

let timerId = null
let pressTimer = null
let noticeTimer = null
let longPressed = false

const cfg = computed(() => LEVELS[level.value])
const remaining = computed(() => cfg.value.mines - flagCount.value)
const boardStyle = computed(() => ({
  gridTemplateColumns: `repeat(${cfg.value.cols}, var(--cell))`,
  '--cell': cfg.value.cell + 'px'
}))
// 后端游戏标识：按难度分榜
const gameKey = computed(() => 'minesweeper-' + level.value)
const bestText = computed(() => (me.value && me.value.best ? me.value.best + 's' : '--'))

// ---------- 排行榜接口 ----------
async function fetchLeaderboard() {
  const { data } = await request('/api/game/leaderboard/?game=' + gameKey.value)
  if (data?.code === 200) {
    leaderboard.value = data.data.top || []
    me.value = data.data.me
  }
}

async function submitScore() {
  const { data } = await request('/api/game/score/', {
    method: 'POST',
    body: JSON.stringify({ game: gameKey.value, score: time.value })
  })
  if (data?.code === 200) {
    me.value = { rank: data.data.rank, best: data.data.best, plays: data.data.plays }
  }
  fetchLeaderboard()
}

function neighbors(r, c) {
  const { rows, cols } = cfg.value
  const list = []
  for (let dr = -1; dr <= 1; dr++) {
    for (let dc = -1; dc <= 1; dc++) {
      if (dr === 0 && dc === 0) continue
      const nr = r + dr
      const nc = c + dc
      if (nr >= 0 && nr < rows && nc >= 0 && nc < cols) list.push([nr, nc])
    }
  }
  return list
}

function newGame() {
  stopTimer()
  time.value = 0
  flagCount.value = 0
  status.value = 'ready'
  mode.value = 'reveal'
  notice.value = ''
  const { rows, cols } = cfg.value
  board.value = Array.from({ length: rows }, () =>
    Array.from({ length: cols }, () => ({
      mine: false,
      revealed: false,
      flagged: false,
      adjacent: 0,
      exploded: false
    }))
  )
}

function showNotice(text) {
  notice.value = text
  if (noticeTimer) clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => { notice.value = '' }, 2200)
}

function clearMines() {
  board.value.forEach((row) => row.forEach((cell) => { cell.mine = false; cell.adjacent = 0 }))
}

// 随机撒雷：首点及其周围 3×3 不放雷，保证第一下一定开出一片空地
function scatterMines(safeR, safeC) {
  const { rows, cols, mines } = cfg.value
  const forbidden = new Set()
  for (let dr = -1; dr <= 1; dr++) {
    for (let dc = -1; dc <= 1; dc++) {
      const r = safeR + dr
      const c = safeC + dc
      if (r >= 0 && r < rows && c >= 0 && c < cols) forbidden.add(r + ',' + c)
    }
  }
  let placed = 0
  let guard = 0
  while (placed < mines && guard < 100000) {
    guard++
    const r = Math.floor(Math.random() * rows)
    const c = Math.floor(Math.random() * cols)
    if (board.value[r][c].mine || forbidden.has(r + ',' + c)) continue
    board.value[r][c].mine = true
    placed++
  }
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      if (board.value[r][c].mine) continue
      board.value[r][c].adjacent = neighbors(r, c).filter(([nr, nc]) => board.value[nr][nc].mine).length
    }
  }
}

// 纯逻辑推演：只用数字格给出的确定性信息往前走，完全不靠猜
// 规则一：邻近雷已标全 → 其余未知格必定安全；未知数等于剩余雷数 → 全是雷
// 规则二：两个数字格的未知集互相包含 → 差集里的雷数也能算出来
// 返回 ok 表示整局能不能被推完，firstSafe 是某个 100% 安全的格子
function logicRun(initial) {
  const { rows, cols } = cfg.value
  const R = new Uint8Array(rows * cols)
  const F = new Uint8Array(rows * cols)
  const id = (r, c) => r * cols + c
  const b = board.value
  let hitMine = false
  let firstSafe = null

  const flood = (r, c) => {
    const stack = [[r, c]]
    while (stack.length) {
      const [cr, cc] = stack.pop()
      const i = id(cr, cc)
      if (R[i] || F[i]) continue
      if (b[cr][cc].mine) { hitMine = true; return }
      R[i] = 1
      if (b[cr][cc].adjacent === 0) {
        for (const [nr, nc] of neighbors(cr, cc)) {
          const j = id(nr, nc)
          if (!R[j] && !F[j] && !b[nr][nc].mine) stack.push([nr, nc])
        }
      }
    }
  }

  for (const [r, c] of initial) flood(r, c)
  if (hitMine) return { ok: false, firstSafe: null, opened: 0, total: 0 }

  const unknownOf = (r, c) => neighbors(r, c).filter(([nr, nc]) => !R[id(nr, nc)] && !F[id(nr, nc)])
  const flagNear = (r, c) => neighbors(r, c).filter(([nr, nc]) => F[id(nr, nc)]).length
  const openNumbers = () => {
    const list = []
    for (let r = 0; r < rows; r++) {
      for (let c = 0; c < cols; c++) if (R[id(r, c)] && b[r][c].adjacent > 0) list.push([r, c])
    }
    return list
  }

  for (let loop = 0; loop < 400; loop++) {
    let changed = false
    for (const [r, c] of openNumbers()) {
      const u = unknownOf(r, c)
      if (!u.length) continue
      const rem = b[r][c].adjacent - flagNear(r, c)
      if (rem === 0) {
        for (const [nr, nc] of u) {
          if (!firstSafe) firstSafe = [nr, nc]
          flood(nr, nc)
        }
        changed = true
      } else if (rem === u.length) {
        for (const [nr, nc] of u) F[id(nr, nc)] = 1
        changed = true
      }
      if (hitMine) return { ok: false, firstSafe: null, opened: 0, total: 0 }
    }
    if (changed) continue
    const nums = openNumbers()
    for (const a of nums) {
      for (const d of nums) {
        if (a === d) continue
        if (Math.abs(a[0] - d[0]) > 2 || Math.abs(a[1] - d[1]) > 2) continue
        const ua = unknownOf(a[0], a[1])
        const ud = unknownOf(d[0], d[1])
        if (!ua.length || ud.length <= ua.length) continue
        const setA = new Set(ua.map(([r, c]) => id(r, c)))
        if (!ud.every(([r, c]) => setA.has(id(r, c)))) continue
        const diff = ud.filter(([r, c]) => !setA.has(id(r, c)))
        if (!diff.length) continue
        const rd = (b[d[0]][d[1]].adjacent - flagNear(d[0], d[1])) - (b[a[0]][a[1]].adjacent - flagNear(a[0], a[1]))
        if (rd === 0) {
          for (const [nr, nc] of diff) {
            if (!firstSafe) firstSafe = [nr, nc]
            flood(nr, nc)
          }
          changed = true
        } else if (rd === diff.length) {
          for (const [nr, nc] of diff) F[id(nr, nc)] = 1
          changed = true
        }
        if (hitMine) return { ok: false, firstSafe: null, opened: 0, total: 0 }
      }
    }
    if (!changed) break
  }

  let opened = 0
  let total = 0
  for (let r = 0; r < rows; r++) {
    for (let c = 0; c < cols; c++) {
      if (b[r][c].mine) continue
      total++
      if (R[id(r, c)]) opened++
    }
  }
  return { ok: opened === total, firstSafe, opened, total }
}

// 首点后再布雷：反复重撒，直到这一局用纯逻辑就能推完，彻底不留必须猜的时刻
function placeMines(safeR, safeC) {
  const TRIES = 140
  for (let i = 0; i < TRIES; i++) {
    clearMines()
    scatterMines(safeR, safeC)
    if (logicRun([[safeR, safeC]]).ok) return
  }
}

// 提示：算出当前局面下一个 100% 安全的格子并替你点开
function showHint() {
  if (status.value === 'win' || status.value === 'over') {
    showNotice('本局已结束，开新局再提示')
    return
  }
  if (status.value === 'ready') {
    revealCell(Math.floor(cfg.value.rows / 2), Math.floor(cfg.value.cols / 2))
    return
  }
  const opened = []
  board.value.forEach((row, r) => row.forEach((cell, c) => { if (cell.revealed) opened.push([r, c]) }))
  const res = logicRun(opened)
  if (!res.firstSafe) {
    showNotice('这一局暂时没有可确定的格子')
    return
  }
  const [r, c] = res.firstSafe
  const cell = board.value[r][c]
  if (cell.flagged) {
    cell.flagged = false
    flagCount.value -= 1
    showNotice('已清掉一处标错的旗')
  }
  revealCell(r, c)
}

function revealCell(r, c) {
  if (status.value === 'win' || status.value === 'over') return
  const cell = board.value[r][c]
  if (cell.revealed || cell.flagged) return

  // 首点：布雷并开始计时
  if (status.value === 'ready') {
    placeMines(r, c)
    status.value = 'play'
    startTimer()
  }

  if (cell.mine) {
    cell.exploded = true
    status.value = 'over'
    stopTimer()
    revealAllMines()
    return
  }

  floodReveal(r, c)
  checkWin()
}

// 洪水填充：翻开空白区域及其相邻数字
function floodReveal(r, c) {
  const stack = [[r, c]]
  while (stack.length) {
    const [cr, cc] = stack.pop()
    const cell = board.value[cr][cc]
    if (cell.revealed || cell.flagged || cell.mine) continue
    cell.revealed = true
    if (cell.adjacent === 0) {
      neighbors(cr, cc).forEach(([nr, nc]) => {
        const n = board.value[nr][nc]
        if (!n.revealed && !n.flagged && !n.mine) stack.push([nr, nc])
      })
    }
  }
}

function revealAllMines() {
  board.value.forEach(row => row.forEach(cell => {
    if (cell.mine) cell.revealed = true
  }))
}

function toggleFlag(r, c) {
  if (status.value === 'win' || status.value === 'over') return
  const cell = board.value[r][c]
  if (cell.revealed) return
  cell.flagged = !cell.flagged
  flagCount.value += cell.flagged ? 1 : -1
}

function checkWin() {
  const { rows, cols, mines } = cfg.value
  let safeRevealed = 0
  board.value.forEach(row => row.forEach(cell => {
    if (!cell.mine && cell.revealed) safeRevealed++
  }))
  if (safeRevealed === rows * cols - mines) {
    status.value = 'win'
    stopTimer()
    // 剩余未标的雷自动插旗
    board.value.forEach(row => row.forEach(cell => {
      if (cell.mine && !cell.flagged) {
        cell.flagged = true
        flagCount.value++
      }
    }))
    submitScore()
  }
}

function startTimer() {
  stopTimer()
  timerId = setInterval(() => { time.value++ }, 1000)
}

function stopTimer() {
  if (timerId) {
    clearInterval(timerId)
    timerId = null
  }
}

function changeLevel(key) {
  level.value = key
  newGame()
  fetchLeaderboard()
}

function toggleMode() {
  mode.value = mode.value === 'reveal' ? 'flag' : 'reveal'
}

function onCellClick(r, c) {
  // 长按触发过插旗，忽略随后的 click
  if (longPressed) {
    longPressed = false
    return
  }
  if (mode.value === 'flag') toggleFlag(r, c)
  else revealCell(r, c)
}

function onRightClick(r, c) {
  toggleFlag(r, c)
}

function onTouchStart(e, r, c) {
  longPressed = false
  clearTimeout(pressTimer)
  pressTimer = setTimeout(() => {
    longPressed = true
    toggleFlag(r, c)
    if (navigator.vibrate) navigator.vibrate(30)
  }, 450)
}

function onTouchEnd() {
  clearTimeout(pressTimer)
}

newGame()
onMounted(fetchLeaderboard)
onBeforeUnmount(stopTimer)
</script>

<style scoped>
.game-container {
  max-width: 1400px;
  margin: 0 auto;
  padding: 72px 24px 80px;
}

.game-layout {
  display: grid;
  grid-template-columns: 1fr 320px;
  gap: 24px;
  max-width: 1200px;
  margin: 0 auto;
  align-items: start;
}

.panel {
  background: rgba(20, 24, 50, 0.82);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 16px;
  padding: 24px;
  color: #fff;
}

.board-panel {
  min-width: 0;
  overflow-x: auto;
}

.hud {
  display: flex;
  justify-content: center;
  gap: 32px;
  margin-bottom: 18px;
  font-size: 18px;
  font-weight: 600;
}

.hud-item {
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.12);
  border-radius: 10px;
  padding: 8px 18px;
}

.controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 10px;
  margin-bottom: 20px;
}

.levels {
  display: flex;
  gap: 8px;
}

.level-btn,
.mode-btn,
.hint-btn,
.restart-btn {
  border: 1px solid rgba(134, 59, 255, 0.35);
  background: rgba(134, 59, 255, 0.1);
  color: #d9c9ff;
  border-radius: 999px;
  padding: 8px 16px;
  font-size: 14px;
  cursor: pointer;
}

.level-btn.active {
  background: #863bff;
  color: #fff;
}

.mode-btn.flag {
  background: rgba(224, 82, 82, 0.18);
  border-color: rgba(224, 82, 82, 0.4);
  color: #ffb3b3;
}

.hint-btn {
  background: rgba(255, 196, 87, 0.12);
  border-color: rgba(255, 196, 87, 0.38);
  color: #ffd98a;
}

.notice {
  margin: 10px 0 0;
  font-size: 13px;
  color: #ffd98a;
  text-align: center;
}

.board {
  display: grid;
  gap: 4px;
  margin: 0 auto;
  width: max-content;
  max-width: 100%;
}

.cell {
  width: var(--cell);
  height: var(--cell);
  aspect-ratio: 1;
  border: none;
  border-radius: 6px;
  background: rgba(255, 255, 255, 0.16);
  color: #fff;
  font-weight: 700;
  font-size: clamp(11px, 2.4vw, 16px);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  user-select: none;
  -webkit-user-select: none;
  touch-action: manipulation;
  padding: 0;
}

.cell:not(.open):hover {
  background: rgba(255, 255, 255, 0.26);
}

.cell.open {
  background: rgba(0, 0, 0, 0.35);
  cursor: default;
}

.cell.exploded {
  background: #e05252;
}

.cell.flagged {
  background: rgba(255, 255, 255, 0.16);
}

.n1 { color: #7ab8ff; }
.n2 { color: #7ee08a; }
.n3 { color: #ff8a8a; }
.n4 { color: #c79bff; }
.n5 { color: #ffc46b; }
.n6 { color: #6fd6d6; }
.n7 { color: #eeeeee; }
.n8 { color: #aaaaaa; }

.result {
  margin-top: 18px;
  text-align: center;
  font-size: 18px;
  font-weight: 700;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.result.win { color: #7ee08a; }
.result.over { color: #ff8a8a; }
.result em { font-style: normal; font-size: 14px; color: #c9d2e8; }

.tips {
  margin-top: 16px;
  text-align: center;
  color: #9aa4c4;
  font-size: 13px;
}

/* ---------- 排行榜 ---------- */
.rank-title {
  font-size: 18px;
  margin-bottom: 14px;
}

.me-row {
  display: flex;
  align-items: center;
  gap: 10px;
  background: rgba(134, 59, 255, 0.24);
  border: 1px solid rgba(134, 59, 255, 0.36);
  border-radius: 10px;
  padding: 10px 14px;
  margin-bottom: 14px;
  font-size: 14px;
  color: #f0e7ff;
}

.rank-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  object-fit: cover;
  border: 1px solid rgba(134, 59, 255, 0.2);
  flex-shrink: 0;
  background: #fff;
}

.me-row b {
  color: #fff;
}

.rank-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.rank-list li {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.12);
  border: 1px solid rgba(255, 255, 255, 0.08);
}

.rank-list li.mine {
  background: rgba(134, 59, 255, 0.26);
  border: 1px solid rgba(134, 59, 255, 0.34);
}

.rank-no {
  width: 28px;
  font-weight: 700;
  color: #e2ccff;
}

.rank-name {
  flex: 1;
  font-size: 15px;
  color: #ffffff;
}

.rank-score {
  font-weight: 600;
  color: #ffffff;
}

.rank-empty {
  text-align: center;
  color: #b9c4dc;
  font-size: 14px;
  padding: 16px 0;
}

/* ---------- 返回按钮：全站统一浅色款 ---------- */
.back-btn {
  display: block;
  width: fit-content;
  margin: 28px auto 0;
  padding: 10px 22px;
  border-radius: 999px;
  background: #f5f7f6;
  border: 1px solid #e4e7e6;
  color: #666;
  text-decoration: none;
  font-size: 14px;
}

.back-btn:hover {
  background: linear-gradient(135deg, #eef1fe 0%, #f3eefc 100%);
}

@media (max-width: 900px) {
  .game-layout {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 600px) {
  .game-container {
    padding: 24px 12px 48px;
  }

  .panel {
    padding: 12px;
  }

  .hud {
    gap: 14px;
    font-size: 15px;
  }

  .tips {
    font-size: 12px;
  }
}
</style>
