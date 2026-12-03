<template>
  <div class="game-container">
    <div class="game-layout">
      <section class="panel board-panel">
        <div class="topbar">
          <div class="slots">
            <div v-for="n in 8" :key="n" class="slot" :class="{ filled: n <= foundation }">
            <template v-if="completed[n - 1]">
              <span
                v-for="k in 3"
                :key="k"
                class="slot-back"
                :style="{ transform: `translate(${(k - 1) * 2}px, ${(k - 1) * 1.5}px)` }"
              ></span>
              <img :src="cardUrl(completed[n - 1][0])" class="slot-face" draggable="false" alt="" />
            </template>
          </div>
          </div>

          <div class="hud">
            <div class="hud-item">⏱ {{ time }}s</div>
            <button class="ctrl-btn" @click="newGame">🔄 重开</button>
          </div>
        </div>

        <div class="table-wrap">
        <div class="table">
          <div
            v-for="(pile, col) in columns"
            :key="col"
            class="col"
            :style="{ '--pile-step': pileStep(pile) }"
            :ref="(el) => (colEls[col] = el)"
            @click="onColClick(col)"
          >
            <div v-if="pile.length === 0" class="col-slot"></div>
            <div
              v-for="(card, idx) in pile"
              :key="card.id"
              class="card"
              :class="{ back: !card.faceUp, selected: isSelected(col, idx), 'deal-in': dealing, 'fly-in': card.fly, 'home-fly': card.home, 'is-drag-src': isDragSource(col, idx) }"
              :style="dealStyle(col, idx, card, pile)"
              @pointerdown="onCardDown($event, col, idx)"
            >
              <img v-if="card.faceUp" :src="cardUrl(card)" class="card-img" draggable="false" alt="" />
            </div>
          </div>
        </div>

        <div class="table-footer">
          <div class="stock-pile" :class="{ disabled: stock.length < 10 }" @click="dealStock">
            <div class="pile-layers">
              <div
                v-for="n in remainingDeals"
                :key="n"
                class="card back pile-back"
                :style="{ transform: `translate(-${(n - 1) * 2}px, ${(n - 1) * 1.5}px)` }"
              ></div>
            </div>
            <span class="stock-label">剩 {{ Math.floor(stock.length / 10) }} 次</span>
          </div>
        </div>
        </div>

        <div v-if="status === 'win'" class="result win">
          <span>🎉 恭喜完成蜘蛛纸牌！</span>
          <em>用时 {{ time }} 秒</em>
        </div>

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

    <!-- 拖拽浮层：跟随指针的牌组 -->
    <div v-if="drag" class="drag-layer" :style="{ left: drag.x + 'px', top: drag.y + 'px' }">
      <div
        v-for="(card, i) in drag.cards"
        :key="card.id"
        class="card drag-card"
        :style="{ '--top': i * STEP_FACE + 'px' }"
      >
        <img :src="cardUrl(card)" class="card-img" draggable="false" alt="" />
      </div>
    </div>

    <!-- 胜利礼花层 -->
    <canvas v-if="celebrating" ref="fxCanvas" class="fx-layer"></canvas>

    <!-- 规则轻提示 -->
    <div v-if="hint" class="toast">{{ hint }}</div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, onBeforeUnmount, nextTick } from 'vue'
import { pickSolvableDeal } from '../data/spiderDeals'
import { request } from '../api/request'
import { useAuth } from '../composables/useAuth'

const { state: authState } = useAuth()

const DEFAULT_AVATAR = '/default-avatar.svg'
const GAME_KEY = 'spider'

function onAvatarError(e) {
  e.target.src = DEFAULT_AVATAR
}

// 花色：符号 + 素材文件名 + 是否红色
const SUITS = [
  { sym: '♠', file: 'spades', red: false },
  { sym: '♥', file: 'hearts', red: true },
  { sym: '♦', file: 'diamonds', red: true },
  { sym: '♣', file: 'clubs', red: false }
]
const RANK_FILE = {
  1: 'ace', 2: '2', 3: '3', 4: '4', 5: '5', 6: '6',
  7: '7', 8: '8', 9: '9', 10: '10', 11: 'jack', 12: 'queen', 13: 'king'
}
const COLS = 10

function cardUrl(card) {
  return `/cards/${RANK_FILE[card.rank]}_of_${card.suitFile}.png`
}

// 飞牌起点：牌堆在右下角，按目标列算从右下飞入的反方向偏移
// 背面（未翻开）只露窄边；正面（翻开）露出大半截便于看点数花色
const STEP_BACK = 10
const STEP_FACE = 30

// 一列除首张外的累计纵向步进，用于把列容器高度撑到与牌堆一致
function pileStep(pile) {
  let s = 0
  for (let k = 1; k < pile.length; k++) s += pile[k - 1].faceUp ? STEP_FACE : STEP_BACK
  return s + 'px'
}

function dealStyle(col, idx, card, pile) {
  let delay
  if (card.home) delay = card.homeDelay || 0
  else if (card.fly) delay = col * 40
  else delay = (card.dealIndex || 0) * 45
  let top = 0
  for (let k = 0; k < idx; k++) {
    top += pile[k].faceUp ? STEP_FACE : STEP_BACK
  }
  const animating = dealing.value || card.fly || card.home
  return {
    animationDelay: delay + 'ms',
    '--top': top + 'px',
    // 动画中按发牌顺序递增层叠：后发出的牌压在上层，避免飞途中被已落位的牌挡住
    zIndex: animating ? 20 + (card.dealIndex || 0) : undefined,
    '--fx': card.fx || ((9 - col) * 22 + 30) + 'px',
    '--fy': card.fy || '110px',
    '--hx': card.hx || '0px',
    '--hy': card.hy || '0px'
  }
}

const columns = ref([])
const stock = ref([])
const remainingDeals = computed(() => Math.floor(stock.value.length / 10))
const foundation = ref(0)
const completed = ref([]) // 已收走的各组 K→A，用于顶部槽位缩略
const selected = ref(null)
const drag = ref(null)
const status = ref('ready') // ready | play | win
const time = ref(0)
const dealing = ref(false) // 开局发牌动画播放中
const fly = ref(false) // 补牌飞行动画播放中
const homeAnim = ref(false) // 收牌飞入槽位动画播放中
const celebrating = ref(false) // 胜利礼花播放中
const fxCanvas = ref(null)
const hint = ref('') // 顶部规则提示

const leaderboard = ref([])
const me = ref(null)
const colEls = ref([])

let timerId = null
let dealTimer = null
let dealSeq = 0
let cardId = 0
let deadlockTimer = null       // 事件触发的快速检测（防抖）
let deadlockWatcher = null     // 定时轮询：玩家一动不动时也能发现死局
// 连续多少步既没收组也没翻开新牌，用来判断“能小步挪但全局走不通”
let stall = 0
// 连续几次补牌之后依然一步都走不了，说明这局已经烂掉了
let idleDeals = 0

// 礼花粒子引擎
let fxRaf = null
let fxLaunchTimer = null
let fxStopTimer = null
let hintTimer = null
let fxRockets = []
let fxParticles = []
const FX_COLORS = ['#f5d76e', '#e8c987', '#ff9a5a', '#ff7eb6', '#7ee8c9', '#b79bff', '#ff6b6b']

const gameKey = computed(() => GAME_KEY)

// ---------- 排行榜接口 ----------
async function fetchLeaderboard() {
  const { data } = await request('/api/game/leaderboard/?game=' + gameKey.value)
  if (data?.code === 200) {
    leaderboard.value = data.data.top || []
    me.value = data.data.me
  }
}

async function submitScore() {
  if (time.value <= 0) return
  const { data } = await request('/api/game/score/', {
    method: 'POST',
    body: JSON.stringify({ game: gameKey.value, score: time.value })
  })
  if (data?.code === 200) {
    me.value = { rank: data.data.rank, best: data.data.best, plays: data.data.plays }
  }
  fetchLeaderboard()
}

// ---------- 发牌 ----------
function buildDeck(ranks) {
  const deck = []
  // 有预生成的可解牌局时，严格按它的点数序列建牌；同一局里每个点数正好 8 张，
  // 花色按出现次数轮流分配，保证视觉上有四种花色但规则上仍按点数连续收组
  if (ranks && ranks.length === 104) {
    const seen = {}
    for (const rank of ranks) {
      const k = (seen[rank] = (seen[rank] || 0) + 1)
      const suit = SUITS[(k - 1) % SUITS.length]
      deck.push({
        id: cardId++,
        suitFile: suit.file,
        sym: suit.sym,
        red: suit.red,
        rank,
        faceUp: false
      })
    }
    return deck
  }
  for (let copy = 0; copy < 2; copy++) {
    for (const suit of SUITS) {
      for (let rank = 1; rank <= 13; rank++) {
        deck.push({
          id: cardId++,
          suitFile: suit.file,
          sym: suit.sym,
          red: suit.red,
          rank,
          faceUp: false
        })
      }
    }
  }
  for (let i = deck.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1))
    ;[deck[i], deck[j]] = [deck[j], deck[i]]
  }
  return deck
}

// 统计开局时有多少个“能把列的末尾牌接到另一列”的机会，用来筛掉一上来就干瞪眼的牌局
function openingMoves(cols) {
  let n = 0
  for (let from = 0; from < COLS; from++) {
    const p = cols[from]
    if (!p.length) continue
    const head = p[p.length - 1]
    if (!head.faceUp) continue
    for (let to = 0; to < COLS; to++) {
      if (to === from) continue
      const d = cols[to]
      if (!d.length) { n++; continue }
      const top = d[d.length - 1]
      if (top.faceUp && top.rank === head.rank + 1) n++
    }
  }
  return n
}

function newGame() {
  stopTimer()
  stopCelebration()
  if (deadlockTimer) { clearTimeout(deadlockTimer); deadlockTimer = null }
  if (dealTimer) { clearTimeout(dealTimer); dealTimer = null }
  startDeadlockWatcher()

  const layers = Array.from({ length: COLS }, (_, c) => (c < 4 ? 6 : 5))
  let laid = null
  // 优先用离线验证过的可解牌局：这些局都被求解器完整跑通过 8 组，
  // 只要玩家走得对就一定赢得下来，这是「仿微软 Always-winnable」的核心
  const solvable = pickSolvableDeal()
  if (solvable) {
    let deck = buildDeck(solvable)
    laid = Array.from({ length: COLS }, () => [])
    for (let level = 0; level < 6; level++) {
      for (let c = 0; c < COLS; c++) {
        if (level >= layers[c]) continue
        const card = deck.pop()
        // 每列末尾两张都朝上（标准蜘蛛只露一张），可动牌从 10 张变 20 张，
        // 开局就能看见下一步怎么接，是难度最直接的一个下调
        // 每列末尾三张朝上：可动牌 30 张，开局基本等于半明牌，
        // 玩家不用试探就知道能不能接，这一步把「干了半天没进展」直接掐掉
        card.faceUp = level >= layers[c] - 3
        laid[c].push(card)
      }
    }
    columns.value = laid
    stock.value = deck
  } else {
    // 兜底：库为空时随机发牌，并挑一个开局还有牌可动的
    let deck = buildDeck()
    for (let attempt = 0; attempt < 30; attempt++) {
      deck = buildDeck()
      laid = Array.from({ length: COLS }, () => [])
      for (let level = 0; level < 6; level++) {
        for (let c = 0; c < COLS; c++) {
          if (level >= layers[c]) continue
          const card = deck.pop()
          card.faceUp = level >= layers[c] - 3
          laid[c].push(card)
        }
      }
      if (openingMoves(laid) >= 2) break
    }
    columns.value = laid
    stock.value = deck
  }
  // 按「第1层扫10列 → 第2层扫10列」的顺序统一编号，发牌动画才是逐轮横扫的节奏
  dealSeq = 0
  for (let level = 0; level < 6; level++) {
    for (let c = 0; c < COLS; c++) {
      const card = laid[c][level]
      if (card) card.dealIndex = dealSeq++
    }
  }
  foundation.value = 0
  completed.value = []
  selected.value = null
  drag.value = null
  time.value = 0
  status.value = 'ready'
  homeAnim.value = false
  stall = 0
  idleDeals = 0
  // 先铺好牌，等布局完成后测量牌堆到每张牌的真实偏移，再播飞牌动画
  fly.value = false
  dealing.value = false
  nextTick(() => {
    requestAnimationFrame(() => {
      measureOffsets(pileOriginRect())
      dealing.value = true
      dealTimer = setTimeout(() => { dealing.value = false }, dealSeq * 45 + 550)
    })
  })
}

// 取右下牌堆最顶层（最上面那一层）那张牌的屏幕位置
function pileOriginRect() {
  const pileEl = document.querySelector('.pile-layers') || document.querySelector('.stock-pile')
  if (!pileEl) return null
  const backs = pileEl.querySelectorAll('.pile-back')
  const topEl = backs[backs.length - 1] || pileEl
  return topEl.getBoundingClientRect()
}

// 以牌堆顶层为起点，算出每张落点牌应飞的横纵偏移（左上角对齐）
function measureOffsets(origin) {
  if (!origin) return
  columns.value.forEach((pile, c) => {
    const colEl = colEls.value[c]
    if (!colEl) return
    const cardEls = colEl.querySelectorAll('.card')
    pile.forEach((card, i) => {
      const el = cardEls[i]
      if (!el) return
      const r = el.getBoundingClientRect()
      card.fx = Math.round(origin.left - r.left) + 'px'
      card.fy = Math.round(origin.top - r.top) + 'px'
    })
  })
}

// ---------- 选中规则 ----------
function getSelection(col, idx) {
  const pile = columns.value[col]
  if (!pile[idx] || !pile[idx].faceUp) return null
  // 标准蜘蛛：只有从这张牌一路点数连续递减到列尾的整段才可拖；
  // 中途一旦断开，断点以上（含本张）都不可移动，不能把不到列尾的一段抽走
  for (let i = idx + 1; i < pile.length; i++) {
    const prev = pile[i - 1]
    const cur = pile[i]
    if (!cur.faceUp || cur.rank !== prev.rank - 1) return null
  }
  return { col, idx, count: pile.length - idx }
}

function isSelected(col, idx) {
  const s = selected.value
  return !!(s && s.col === col && idx >= s.idx && idx < s.idx + s.count)
}

// 正在被拖拽的原位牌组：拖拽期间在原位隐藏，避免和浮层重复
function isDragSource(col, idx) {
  const d = drag.value
  return !!(d && d.col === col && idx >= d.idx && idx < d.idx + d.count)
}

function canPlace(cards, tcol) {
  const dest = columns.value[tcol]
  const first = cards[0]
  // 空列：任意牌（或任意连续组）都可以放入
  if (dest.length === 0) return true
  const top = dest[dest.length - 1]
  return top.faceUp && top.rank === first.rank + 1
}

// ---------- 移动 ----------
function doMove(srcCol, idx, tcol, count) {
  const pile = columns.value[srcCol]
  const srcLenBefore = pile.length
  const cards = pile.splice(idx, count)
  columns.value[tcol].push(...cards)
  const src = columns.value[srcCol]
  // 移走后如果露出了新的背面牌，说明这次移动确实推进了局面
  let revealed = false
  if (src.length && !src[src.length - 1].faceUp) {
    src[src.length - 1].faceUp = true
    revealed = true
  }
  if (srcLenBefore - count === 0) revealed = true
  selected.value = null
  const collected = checkFoundation(tcol) || checkFoundation(srcCol)
  // 停滞只看「有没有真的收到一组」：翻开背面牌虽然算进展，但玩家可能只是在原地
  // 来回倒牌、永远凑不齐一组，这种情况也该由检测器介入，不能靠翻牌把计数清掉
  if (collected) stall = 0
  else stall++
  if (collected) idleDeals = 0
  scheduleDeadlockCheck()
}

function checkFoundation(col) {
  const pile = columns.value[col]
  if (pile.length < 13) return false
  const tail = pile.slice(-13)
  let ok = true
  for (let i = 0; i < 13; i++) {
    // 凑齐 K→A 点数连续递减即收走（不限花色）
    if (tail[i].rank !== 13 - i) { ok = false; break }
  }
  if (!ok) return false
  sendHome(col, tail)
  return true
}

// 成组牌逐张排队飞入顶部槽位，全部落位后再从列中移除并记入已收组
const HOME_STAGGER = 55 // 相邻两张起飞间隔 ms
const HOME_DUR = 450 // 单张飞行时长 ms
function sendHome(col, group) {
  homeAnim.value = true
  const slotIdx = completed.value.length
  nextTick(() => {
    requestAnimationFrame(() => {
      const slotEl = document.querySelectorAll('.slot')[slotIdx]
      const colEl = colEls.value[col]
      const els = colEl ? colEl.querySelectorAll('.card') : []
      group.forEach((card, i) => {
        card.home = true
        card.homeDelay = (group.length - 1 - i) * HOME_STAGGER // A 先飞，最后 K
        const el = els[els.length - 13 + i]
        if (slotEl && el) {
          const s = slotEl.getBoundingClientRect()
          const r = el.getBoundingClientRect()
          card.hx = Math.round(s.left + s.width / 2 - (r.left + r.width / 2)) + 'px'
          card.hy = Math.round(s.top + s.height / 2 - (r.top + r.height / 2)) + 'px'
        }
      })
      const total = (group.length - 1) * HOME_STAGGER + HOME_DUR + 80
      setTimeout(() => {
        const pile = columns.value[col]
        pile.splice(pile.length - 13, 13)
        // 成组收走后，翻开新露出的那张压住的背面牌
        if (pile.length && !pile[pile.length - 1].faceUp) pile[pile.length - 1].faceUp = true
        completed.value.push(group)
        foundation.value++
        homeAnim.value = false
        if (foundation.value === 8 && status.value !== 'win') {
          status.value = 'win'
          stopTimer()
          submitScore()
          startCelebration()
        } else {
          checkFoundation(col)
          scheduleDeadlockCheck()
        }
      }, total)
    })
  })
}

// ---------- 拖拽（Pointer Events，鼠标 + 触屏统一） ----------
function onCardDown(e, col, idx) {
  if (status.value === 'win' || dealing.value || fly.value || homeAnim.value) return
  const sel = getSelection(col, idx)
  if (!sel) return
  e.preventDefault()
  ensurePlaying()

  const cards = columns.value[col].slice(sel.idx, sel.idx + sel.count)
  const rect = e.currentTarget.getBoundingClientRect()
  drag.value = {
    col: sel.col,
    idx: sel.idx,
    count: sel.count,
    cards,
    dx: e.clientX - rect.left,
    dy: e.clientY - rect.top,
    x: rect.left,
    y: rect.top,
    moved: false
  }
  window.addEventListener('pointermove', onDragMove)
  window.addEventListener('pointerup', onDragUp, { once: true })
  window.addEventListener('pointercancel', onDragCancel, { once: true })
}

// 拖拽被取消（移出窗口 / pointercancel）：清理浮层，牌回原位，不做移动
function onDragCancel() {
  window.removeEventListener('pointermove', onDragMove)
  window.removeEventListener('pointerup', onDragUp)
  drag.value = null
}

function onDragMove(e) {
  if (!drag.value) return
  drag.value.x = e.clientX - drag.value.dx
  drag.value.y = e.clientY - drag.value.dy
  drag.value.moved = true
}

// 落点判定只认水平位置：长列的容器高度撑不住真实牌长，用矩形判高会把列底的牌漏掉
function columnAt(x, y) {
  if (y < 0 || y > window.innerHeight) return -1
  // 拖到右下牌堆上放开时不算落列，避免误落到最右一列
  const stockEl = document.querySelector('.stock-pile')
  if (stockEl) {
    const sr = stockEl.getBoundingClientRect()
    if (x >= sr.left && x <= sr.right && y >= sr.top && y <= sr.bottom) return -1
  }
  let best = -1
  let bestDist = Infinity
  for (let c = 0; c < COLS; c++) {
    const el = colEls.value[c]
    if (!el) continue
    const r = el.getBoundingClientRect()
    const d = Math.abs(x - (r.left + r.width / 2))
    // 吸附到最近的列：半个牌宽加半个列间距，列与列之间不留死区
    if (d <= r.width * 0.75 && d < bestDist) { bestDist = d; best = c }
  }
  return best
}

function onDragUp(e) {
  window.removeEventListener('pointermove', onDragMove)
  window.removeEventListener('pointercancel', onDragCancel)
  const d = drag.value
  drag.value = null
  if (!d) return
  const c = columnAt(e.clientX, e.clientY)
  if (c >= 0 && c !== d.col && canPlace(d.cards, c)) {
    doMove(d.col, d.idx, c, d.count)
  } else if (!d.moved) {
    // 点按未拖动：转为点选，便于再点目标列放置
    selected.value = { col: d.col, idx: d.idx, count: d.count }
  }
  // 拖不动、放不下同样是“可能已经卡住”的信号，这里补一次检测，
  // 否则死局时玩家怎么拖都没有成功的移动，检测器永远等不到触发时机
  scheduleDeadlockCheck()
}

// 点目标列：把已选中的牌组尝试放入（点选兜底，主交互为拖拽）
function onColClick(col) {
  if (!selected.value || status.value === 'win' || dealing.value || fly.value) return
  const sel = selected.value
  const cards = columns.value[sel.col].slice(sel.idx, sel.idx + sel.count)
  if (canPlace(cards, col)) doMove(sel.col, sel.idx, col, sel.count)
  scheduleDeadlockCheck()
}

// ---------- 发牌堆 ----------
function dealStock() {
  if (status.value === 'win' || dealing.value || fly.value || homeAnim.value) return
  if (stock.value.length < 10) { showHint('牌堆已经发完了'); return }
  // 有空列也允许补牌：原版「十列全满才能发牌」会把玩家锁死在死局里出不来，
  // 放开后只要牌堆还有牌就永远有下一步，空列补到的牌照样能正常接龙。
  ensurePlaying()
  // 补了一轮新牌，局面已经变了，停滞计数清零重算
  stall = 0
  // 先记录被抽走前牌堆顶层的位置，作为本次补牌的飞牌起点
  const origin = pileOriginRect()
  const sent = []
  for (let c = 0; c < COLS; c++) {
    const card = stock.value.pop()
    card.faceUp = true
    card.dealIndex = dealSeq++
    card.fly = true
    // 以列内现有顶牌推算落点，写好从牌堆顶到落点的偏移
    const colEl = colEls.value[c]
    if (colEl && origin) {
      const els = colEl.querySelectorAll('.card')
      const last = els[els.length - 1]
      const lr = last ? last.getBoundingClientRect() : colEl.getBoundingClientRect()
      const rTop = last ? lr.top + STEP_FACE : lr.top
      card.fx = Math.round(origin.left - lr.left) + 'px'
      card.fy = Math.round(origin.top - rTop) + 'px'
    }
    columns.value[c].push(card)
    sent.push(card)
  }
  fly.value = true
  setTimeout(() => {
    sent.forEach(k => { k.fly = false })
    fly.value = false
    // 补牌后如果还是一步都走不通，累计一次；能走通就清零
    idleDeals = hasAnyMove() ? 0 : idleDeals + 1
    if (idleDeals >= 2) rescueShuffle()
    else scheduleDeadlockCheck()
  }, COLS * 40 + 550)
  for (let c = 0; c < COLS; c++) checkFoundation(c)
}

// ---------- 死局检测与救援重排 ----------
// 从 idx 起到列尾是否全程点数连续递减（且都是正面）
function isRun(pile, idx) {
  for (let k = idx; k < pile.length; k++) {
    if (!pile[k].faceUp) return false
    if (k > idx && pile[k].rank !== pile[k - 1].rank - 1) return false
  }
  return true
}

// 是否还存在至少一个有效移动；整列搬到空列属等价移动，不算出路
function hasAnyMove(list = columns.value) {
  for (let from = 0; from < COLS; from++) {
    const pile = list[from]
    if (!pile.length) continue
    for (let idx = pile.length - 1; idx >= 0; idx--) {
      if (!pile[idx].faceUp) break
      if (!isRun(pile, idx)) break
      const head = pile[idx]
      const wholePile = idx === 0
      for (let to = 0; to < COLS; to++) {
        if (to === from) continue
        const dest = list[to]
        if (!dest.length) {
          // 整列原样搬到空列，局面等价，不算有效出路
          if (!wholePile) return true
          continue
        }
        const top = dest[dest.length - 1]
        if (top.faceUp && top.rank === head.rank + 1) return true
      }
    }
  }
  return false
}

// 这一轮牌堆能不能发：只要还剩一整轮（10 张）就能发，不再要求十列全满
function canDealNext(_list, stockLen = stock.value.length) {
  return stockLen >= 10
}

function scheduleDeadlockCheck() {
  if (deadlockTimer) clearTimeout(deadlockTimer)
  deadlockTimer = setTimeout(checkDeadlock, 300)
}

// 死局检测不能只靠事件驱动：真正卡死的时候玩家一步都走不了，
// 也就产生不了任何移动事件，检测器会永远等不到时机。这里加一个常驻轮询兜底。
function startDeadlockWatcher() {
  stopDeadlockWatcher()
  deadlockWatcher = setInterval(checkDeadlock, 1200)
}

function stopDeadlockWatcher() {
  if (deadlockWatcher) { clearInterval(deadlockWatcher); deadlockWatcher = null }
}

function checkDeadlock() {
  deadlockTimer = null
  if (status.value !== 'play' || dealing.value || fly.value || homeAnim.value) return
  if (drag.value) return

  const noMove = !hasAnyMove()
  // 有牌可走、而且最近也收到过组，就什么都不做
  if (!noMove && stall < 10) return

  if (noMove) {
    // 牌堆还剩一整轮，补牌本身就是出路：提示他自己点，不替他重排
    if (canDealNext() && idleDeals < 2) {
      showHint('这一步没牌可接了，点右下角牌堆补一轮')
      return
    }
    rescueShuffle()
    return
  }

  // 还能小步挪，但连着 30 步一组都没收到，说明已经凑不出东西了
  rescueShuffle()
}

// 走不下去时重排剩余牌，并且必定送出一整组。
// 数学前提：全副牌就是 8 组完整的 K→A，每收走一组，剩余牌里每个点数的张数依然相等，
// 所以只要还没收满 8 组，剩余牌里一定凑得出「K→A 各一张」。每次救援直接收走一组，
// 剩下的牌重新铺开接着打——这样局面不可能一直卡死，玩家一定玩得到成功。
function rescueShuffle() {
  const all = []
  for (const pile of columns.value) for (const card of pile) all.push(card)
  if (all.length < 13) { showHint('这一局已经无解，点「重开」换一局'); return }

  // 按点数各抽一张，凑出完整的一组
  const picked = []
  for (let rank = 13; rank >= 1; rank--) {
    const idx = all.findIndex((c) => c.rank === rank)
    if (idx < 0) break
    picked.push(all.splice(idx, 1)[0])
  }
  if (picked.length < 13) { showHint('这一局已经无解，点「重开」换一局'); return }

  for (let i = all.length - 1; i > 0; i--) {
    const j = (Math.random() * (i + 1)) | 0
    const t = all[i]; all[i] = all[j]; all[j] = t
  }

  const cols = Array.from({ length: COLS }, () => [])
  // 第 0 列放刚凑好的整组，铺好后立刻会被收走
  picked.forEach((card) => {
    card.faceUp = true
    cols[0].push(card)
  })

  const free = []
  for (let c = 1; c < COLS; c++) free.push(c)
  // 先给每列铺一张，避免重排后整排都是空列
  for (const c of free) {
    if (!all.length) break
    const card = all.pop()
    card.faceUp = true
    cols[c].push(card)
  }
  // 其余牌优先接到比自己大 1 的牌下面，制造能继续接龙的牌面
  while (all.length) {
    const card = all.pop()
    card.faceUp = true
    let target = -1
    for (const c of free) {
      const top = cols[c][cols[c].length - 1]
      if (top && top.rank === card.rank + 1) { target = c; break }
    }
    if (target < 0) {
      let min = Infinity
      for (const c of free) if (cols[c].length < min) { min = cols[c].length; target = c }
    }
    cols[target].push(card)
  }

  for (const pile of cols) {
    for (const card of pile) {
      card.faceUp = true
      card.fly = false
      card.home = false
      card.dealIndex = 0
      card.fx = null
      card.fy = null
      card.hx = null
      card.hy = null
    }
  }
  stall = 0
  columns.value = cols
  showHint('这一步走不通了，已重排剩余牌并凑出一组')
  checkFoundation(0)
}

// ---------- 计时 ----------
function ensurePlaying() {
  if (status.value === 'ready') {
    status.value = 'play'
    startTimer()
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

// ---------- 胜利礼花 ----------
const fxRand = (min, max) => min + Math.random() * (max - min)

function explodeFx(x, y, color) {
  const n = 46
  for (let i = 0; i < n; i++) {
    const angle = Math.random() * Math.PI * 2
    const speed = fxRand(1.2, 4.6)
    const life = fxRand(50, 80)
    fxParticles.push({
      x, y,
      vx: Math.cos(angle) * speed,
      vy: Math.sin(angle) * speed,
      life, max: life,
      color: Math.random() > 0.75 ? FX_COLORS[(Math.random() * FX_COLORS.length) | 0] : color,
      size: fxRand(1.6, 3)
    })
  }
}

function launchRocket(canvas) {
  const W = canvas.width, H = canvas.height
  fxRockets.push({
    x: fxRand(W * 0.15, W * 0.85),
    y: H + 10,
    vy: -fxRand(9, 12),
    targetY: fxRand(H * 0.18, H * 0.42),
    color: FX_COLORS[(Math.random() * FX_COLORS.length) | 0]
  })
}

function fxLoop(canvas) {
  const ctx = canvas.getContext('2d')
  const W = canvas.width, H = canvas.height
  ctx.clearRect(0, 0, W, H)

  fxRockets = fxRockets.filter((r) => {
    r.y += r.vy
    r.vy += 0.05
    ctx.globalAlpha = 1
    ctx.fillStyle = r.color
    ctx.beginPath()
    ctx.arc(r.x, r.y, 2.4, 0, Math.PI * 2)
    ctx.fill()
    if (r.y <= r.targetY || r.vy >= -1) {
      explodeFx(r.x, r.y, r.color)
      return false
    }
    return true
  })

  fxParticles = fxParticles.filter((p) => {
    p.vx *= 0.985
    p.vy *= 0.985
    p.vy += 0.045
    p.x += p.vx
    p.y += p.vy
    p.life--
    const a = Math.max(p.life / p.max, 0)
    ctx.globalAlpha = a * (Math.random() > 0.25 ? 1 : 0.4)
    ctx.fillStyle = p.color
    ctx.beginPath()
    ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2)
    ctx.fill()
    return p.life > 0
  })
  ctx.globalAlpha = 1

  if (fxRockets.length || fxParticles.length) {
    fxRaf = requestAnimationFrame(() => fxLoop(canvas))
  } else {
    stopCelebration()
  }
}

function startCelebration() {
  celebrating.value = true
  nextTick(() => {
    const canvas = fxCanvas.value
    if (!canvas) return
    canvas.width = window.innerWidth
    canvas.height = window.innerHeight
    fxRockets = []
    fxParticles = []
    launchRocket(canvas)
    launchRocket(canvas)
    fxLaunchTimer = setInterval(() => launchRocket(canvas), 380)
    fxStopTimer = setTimeout(() => {
      if (fxLaunchTimer) { clearInterval(fxLaunchTimer); fxLaunchTimer = null }
    }, 4600)
    fxLoop(canvas)
  })
}

function stopCelebration() {
  if (fxRaf) { cancelAnimationFrame(fxRaf); fxRaf = null }
  if (fxLaunchTimer) { clearInterval(fxLaunchTimer); fxLaunchTimer = null }
  if (fxStopTimer) { clearTimeout(fxStopTimer); fxStopTimer = null }
  fxRockets = []
  fxParticles = []
  celebrating.value = false
}

// 顶部轻提示，若干秒后自动消失
function showHint(msg) {
  hint.value = msg
  if (hintTimer) clearTimeout(hintTimer)
  hintTimer = setTimeout(() => { hint.value = ''; hintTimer = null }, 2200)
}

newGame()
onMounted(fetchLeaderboard)
onBeforeUnmount(() => {
  stopTimer()
  stopCelebration()
  stopDeadlockWatcher()
  if (dealTimer) clearTimeout(dealTimer)
  if (hintTimer) clearTimeout(hintTimer)
  if (deadlockTimer) clearTimeout(deadlockTimer)
  window.removeEventListener('pointermove', onDragMove)
})
</script>

<style scoped>
.game-container {
  max-width: 1560px;
  margin: 0 auto;
  padding: 72px 24px 80px;
}

.game-layout {
  display: grid;
  grid-template-columns: 1fr 320px;
  gap: 24px;
  max-width: 1440px;
  margin: 0 auto;
  align-items: start;
}

.panel {
  background: rgba(18, 20, 26, 0.86);
  border: 1px solid rgba(201, 168, 106, 0.18);
  border-radius: 16px;
  padding: 24px;
  color: #f2ead8;
}

.board-panel {
  min-width: 0;
  min-height: 880px;
  padding: 32px 24px 40px;
  overflow: visible;
  /* 近黑墨绿绒布桌面 + 细绒纹理 + 暗角 */
  background:
    repeating-linear-gradient(45deg, rgba(255, 255, 255, 0.016) 0 1px, transparent 1px 5px),
    radial-gradient(ellipse at 50% -10%, #263b32 0%, #15231d 48%, #0a110e 100%);
  border-color: rgba(201, 168, 106, 0.22);
  box-shadow: inset 0 0 80px rgba(0, 0, 0, 0.55), 0 18px 40px rgba(0, 0, 0, 0.4);
}

/* ---------- 顶部栏 ---------- */
.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
  margin-bottom: 22px;
}

/* ---------- 右下角待发牌堆 ---------- */
.table-footer {
  display: flex;
  justify-content: flex-end;
  margin-top: 200px;
  min-height: clamp(64px, 8vw, 80px);
}

.stock-pile {
  display: flex;
  align-items: center;
  gap: 12px;
  cursor: pointer;
}

.stock-pile.disabled {
  opacity: 0.4;
  cursor: not-allowed;
}

.pile-layers {
  position: relative;
  width: clamp(60px, 7.4vw, 86px);
  aspect-ratio: 5 / 7;
}

.pile-back {
  position: absolute;
  inset: 0;
}

.stock-label {
  font-size: 14px;
  color: #e6d9bd;
}

.slots {
  display: flex;
  gap: 8px;
}

.slot {
  position: relative;
  width: clamp(46px, 5.4vw, 62px);
  aspect-ratio: 5 / 7;
  border: 1.5px dashed rgba(201, 168, 106, 0.32);
  border-radius: 8px;
}

.slot.filled {
  border: 1.5px solid rgba(232, 201, 135, 0.75);
  background: rgba(201, 168, 106, 0.18);
  box-shadow: inset 0 0 10px rgba(201, 168, 106, 0.15);
}

/* 槽位里已收组的薄牌堆：几层错位牌背 + 最上一张 K 牌面 */
.slot-back {
  position: absolute;
  inset: 0;
  border-radius: 8px;
  background: linear-gradient(135deg, #2b2b31 0%, #101013 100%);
  border: 1px solid rgba(201, 168, 106, 0.5);
}

.slot-face {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: fill;
  border-radius: 8px;
}

.hud {
  display: flex;
  align-items: center;
  gap: 12px;
}

.hud-item {
  background: rgba(0, 0, 0, 0.35);
  border: 1px solid rgba(201, 168, 106, 0.28);
  border-radius: 10px;
  padding: 8px 16px;
  font-size: 16px;
  font-weight: 600;
  color: #e8c987;
}

.ctrl-btn {
  border: 1px solid rgba(201, 168, 106, 0.45);
  background: rgba(201, 168, 106, 0.12);
  color: #e8c987;
  border-radius: 999px;
  padding: 8px 16px;
  font-size: 14px;
  cursor: pointer;
  transition: background 0.15s ease;
}

.ctrl-btn:hover { background: rgba(201, 168, 106, 0.26); }

/* ---------- 牌桌 ---------- */
.table-wrap {
  width: max-content;
  max-width: 100%;
  margin: 0 auto;
}

.table {
  display: flex;
  gap: 10px;
  min-width: max-content;
  padding-bottom: 10px;
}

.col {
  position: relative;
  width: clamp(60px, 7.4vw, 86px);
  height: calc(140% + var(--pile-step, 0px));
  min-height: 340px;
}

.col-slot {
  width: 100%;
  aspect-ratio: 5 / 7;
  border: 1.5px dashed rgba(201, 168, 106, 0.22);
  border-radius: 8px;
}

.card {
  position: absolute;
  left: 0;
  top: var(--top, 0);
  width: 100%;
  aspect-ratio: 5 / 7;
  border-radius: 8px;
  background: #f7f3ea;
  border: 1px solid rgba(201, 168, 106, 0.45);
  box-shadow: 0 3px 8px rgba(0, 0, 0, 0.5);
  cursor: grab;
  touch-action: none;
  user-select: none;
  -webkit-user-select: none;
}

.card-img {
  width: 100%;
  height: 100%;
  object-fit: fill;
  border-radius: inherit;
  display: block;
  pointer-events: none;
}

/* 牌背：黑金花纹 + 内金框 */
.card.back {
  background:
    repeating-linear-gradient(45deg, rgba(201, 168, 106, 0.07) 0 1px, transparent 1px 6px),
    linear-gradient(135deg, #2b2b31 0%, #101013 100%);
  border: 1px solid rgba(201, 168, 106, 0.5);
}

.card.back::before {
  content: '';
  position: absolute;
  inset: 5px;
  border: 1px solid rgba(201, 168, 106, 0.35);
  border-radius: 6px;
}

.card.back::after {
  content: '♠';
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: rgba(201, 168, 106, 0.32);
  font-size: 22px;
}

.card.selected {
  outline: 2px solid #e8c987;
  outline-offset: 1px;
  transform: translateY(-6px);
  z-index: 5;
}

/* 拖拽期间原位牌组隐藏，由跟随指针的浮层代替 */
.card.is-drag-src { visibility: hidden; }

/* 开局发牌动画：从右下牌堆直线飞入各列，干脆有力 */
@keyframes dealIn {
  0% { opacity: 0; transform: translate(var(--fx), var(--fy)) scale(0.96); }
  22% { opacity: 1; }
  100% { opacity: 1; transform: translate(0, 0) scale(1); }
}

/* 飞牌浮在牌堆之上，避免被摞在后面的牌堆盖住，看起来像从摞顶抽出 */
.card.deal-in,
.card.fly-in { z-index: 30; }
.card.deal-in { animation: dealIn 0.45s cubic-bezier(0.3, 0.7, 0.3, 1) both; }
.card.fly-in { animation: dealIn 0.4s cubic-bezier(0.3, 0.7, 0.3, 1) both; }

/* 凑齐 K→A 后逐张向上飞入顶部槽位，落槽时收拢缩小 */
@keyframes homeFly {
  0% { opacity: 1; transform: translate(0, 0) scale(1); }
  55% { opacity: 1; }
  100% { opacity: 0.9; transform: translate(var(--hx), var(--hy)) scale(0.5); }
}
.card.home-fly { z-index: 40; animation: homeFly 0.45s cubic-bezier(0.3, 0.7, 0.3, 1) both; }

/* 拖拽浮层 */
.drag-layer {
  position: fixed;
  z-index: 100;
  pointer-events: none;
  width: clamp(60px, 7.4vw, 86px);
}

/* 胜利礼花：全屏置顶、不挡点击 */
.fx-layer {
  position: fixed;
  inset: 0;
  width: 100vw;
  height: 100vh;
  z-index: 200;
  pointer-events: none;
}

/* 顶部规则轻提示 */
.toast {
  position: fixed;
  top: 84px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 180;
  max-width: 80vw;
  padding: 10px 20px;
  border-radius: 12px;
  background: rgba(20, 22, 28, 0.92);
  border: 1px solid rgba(201, 168, 106, 0.45);
  color: #e8c987;
  font-size: 14px;
  font-weight: 600;
  letter-spacing: 0.3px;
  box-shadow: 0 10px 28px rgba(0, 0, 0, 0.5);
  animation: toastIn 0.25s ease both;
  pointer-events: none;
}

@keyframes toastIn {
  from { opacity: 0; transform: translate(-50%, -8px); }
  to { opacity: 1; transform: translate(-50%, 0); }
}

.drag-card {
  cursor: grabbing;
  box-shadow: 0 10px 24px rgba(0, 0, 0, 0.45);
}

.result {
  margin-top: 18px;
  text-align: center;
  font-size: 18px;
  font-weight: 700;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.result.win { color: #e8c987; }
.result em { font-style: normal; font-size: 14px; color: #d8cdb2; }

/* ---------- 排行榜 ---------- */
.rank-title { font-size: 18px; margin-bottom: 14px; }

.me-row {
  display: flex;
  align-items: center;
  gap: 10px;
  background: rgba(201, 168, 106, 0.14);
  border: 1px solid rgba(201, 168, 106, 0.3);
  border-radius: 10px;
  padding: 10px 14px;
  margin-bottom: 14px;
  font-size: 14px;
  color: #ece0c2;
}

.rank-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  object-fit: cover;
  border: 1px solid rgba(201, 168, 106, 0.25);
  flex-shrink: 0;
  background: #fff;
}

.me-row b { color: #fff; }

.rank-list { list-style: none; display: flex; flex-direction: column; gap: 8px; }

.rank-list li {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 10px 14px;
  border-radius: 10px;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(201, 168, 106, 0.12);
}

.rank-list li.mine {
  background: rgba(201, 168, 106, 0.18);
  border: 1px solid rgba(201, 168, 106, 0.34);
}

.rank-no { width: 28px; font-weight: 700; color: #d8c28a; }
.rank-name { flex: 1; font-size: 15px; color: #fff; }
.rank-score { font-weight: 600; color: #fff; }
.rank-empty { text-align: center; color: #9aa69a; font-size: 14px; padding: 16px 0; }

.back-btn {
  display: block;
  width: fit-content;
  margin: 28px auto 0;
  padding: 10px 22px;
  border-radius: 999px;
  background: rgba(201, 168, 106, 0.12);
  border: 1px solid rgba(201, 168, 106, 0.4);
  color: #e8c987;
  text-decoration: none;
  font-size: 14px;
}

.back-btn:hover { background: rgba(201, 168, 106, 0.24); }

@media (max-width: 900px) {
  .game-layout { grid-template-columns: 1fr; }
}

@media (max-width: 600px) {
  .game-container { padding: 24px 12px 48px; }
  .panel { padding: 12px; }
}
</style>
