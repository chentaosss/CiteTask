<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

const stage = ref<SVGSVGElement>()
const face = ref<SVGGElement>()
const happy = ref(false)
const reduced = window.matchMedia('(prefers-reduced-motion: reduce)')
let frame = 0
let pointer: { x: number; y: number } | undefined
let settleAt = 0
let happyTimer: number | undefined

// 身体以静止画布为基准。瞳孔使用移动中的脸部坐标，头歪向一边也能看准鼠标。
function aim(now: number) {
  frame = 0
  const svg = stage.value
  const head = face.value
  const matrix = head?.getScreenCTM()
  if (!pointer || !svg || !head || !matrix) return
  const box = svg.getBoundingClientRect()
  if (!box.width || !box.height) return
  const dx = (pointer.x - box.left) / box.width - .5
  const dy = (pointer.y - box.top) / box.height - .41
  const reach = Math.max(.48, Math.hypot(dx, dy))
  const local = new DOMPoint(pointer.x, pointer.y).matrixTransform(matrix.inverse())
  const x = local.x - 300
  const y = local.y - 214
  const distance = Math.hypot(x, y, 42)
  svg.style.setProperty('--x', (dx / reach).toFixed(3))
  svg.style.setProperty('--y', (dy / reach).toFixed(3))
  head.style.setProperty('--look-x', (x / distance).toFixed(3))
  head.style.setProperty('--look-y', (y / distance).toFixed(3))
  // 鼠标停下后，等待头部和身体追上再停止测量。
  if (now < settleAt) frame = requestAnimationFrame(aim)
}

function track() {
  if (!pointer || reduced.matches) return
  settleAt = performance.now() + 720
  if (!frame) frame = requestAnimationFrame(aim)
}

function follow(event: PointerEvent) {
  if (event.pointerType === 'touch' || reduced.matches) return
  if (!pointer) stage.value?.setAttribute('data-tracking', '')
  pointer = { x: event.clientX, y: event.clientY }
  track()
}

function pet() {
  if (reduced.matches || happy.value) return
  happy.value = true
  happyTimer = window.setTimeout(() => { happy.value = false }, 1050)
}

function rest() {
  cancelAnimationFrame(frame)
  frame = 0
  pointer = undefined
  clearTimeout(happyTimer)
  happy.value = false
  stage.value?.removeAttribute('data-tracking')
  stage.value?.style.removeProperty('--x')
  stage.value?.style.removeProperty('--y')
  face.value?.style.removeProperty('--look-x')
  face.value?.style.removeProperty('--look-y')
}

onMounted(() => {
  window.addEventListener('pointermove', follow, { passive: true })
  window.addEventListener('resize', track)
  window.addEventListener('focusout', track)
  window.addEventListener('blur', rest)
  document.documentElement.addEventListener('pointerleave', rest)
  reduced.addEventListener('change', rest)
})
onUnmounted(() => {
  rest()
  window.removeEventListener('pointermove', follow)
  window.removeEventListener('resize', track)
  window.removeEventListener('focusout', track)
  window.removeEventListener('blur', rest)
  document.documentElement.removeEventListener('pointerleave', rest)
  reduced.removeEventListener('change', rest)
})
</script>

<template>
  <svg ref="stage" class="spirit" :class="{ happy }" viewBox="0 0 600 540" aria-hidden="true" focusable="false">
    <defs>
      <radialGradient id="fur" cx=".4" cy=".24" r=".8">
        <stop offset=".45" stop-color="#fffefa"/>
        <stop offset=".71" stop-color="#fff0c8"/>
        <stop offset=".9" stop-color="#ffdc9c"/>
        <stop offset="1" stop-color="#e4a65f"/>
      </radialGradient>
      <radialGradient id="paw" cx=".45" cy=".2" r=".86">
        <stop offset=".35" stop-color="white"/>
        <stop offset=".8" stop-color="#ffdc9c"/>
        <stop offset="1" stop-color="#e4a65f"/>
      </radialGradient>
      <linearGradient id="violet" x2=".25" y2="1">
        <stop stop-color="#85bda2"/><stop offset=".52" stop-color="#488b79"/><stop offset="1" stop-color="#1a5046"/>
      </linearGradient>
      <linearGradient id="gold" x2=".28" y2="1">
        <stop stop-color="#fff7ad"/><stop offset=".45" stop-color="#ffcf5a"/><stop offset="1" stop-color="#ff9641"/>
      </linearGradient>
      <linearGradient id="inner-ear" x2="0" y2="1">
        <stop stop-color="#f8a1be"/><stop offset="1" stop-color="#ffdfdf"/>
      </linearGradient>
      <radialGradient id="iris" cy=".95" r=".92">
        <stop stop-color="#85bda2"/><stop offset=".48" stop-color="#296859"/><stop offset="1" stop-color="#183c35"/>
      </radialGradient>
      <linearGradient id="socket" x2="0" y2="1">
        <stop stop-color="#a4c5ad"/><stop offset=".32" stop-color="#fff8e7"/><stop offset="1" stop-color="#fff"/>
      </linearGradient>
      <radialGradient id="page-light">
        <stop stop-color="#fff"/><stop offset=".4" stop-color="#fff5bb" stop-opacity=".9"/>
        <stop offset="1" stop-color="#ffe8bb" stop-opacity="0"/>
      </radialGradient>
      <radialGradient id="blush">
        <stop stop-color="#ff99ad"/><stop offset="1" stop-color="#ffb7cb" stop-opacity="0"/>
      </radialGradient>
      <linearGradient id="paper">
        <stop stop-color="#fff8e7"/><stop offset=".1" stop-color="#fff"/>
        <stop offset=".7" stop-color="#fff8ef"/><stop offset="1" stop-color="#a4c5ad"/>
      </linearGradient>
      <linearGradient id="edge" x2=".15" y2="1">
        <stop stop-color="#fff"/><stop offset="1" stop-color="#85bda2"/>
      </linearGradient>
      <radialGradient id="shadow"><stop stop-color="#296859" stop-opacity=".32"/><stop offset="1" stop-color="#488b79" stop-opacity="0"/></radialGradient>
      <radialGradient id="aura"><stop stop-color="#fffdeb"/><stop offset=".63" stop-color="#fff" stop-opacity=".58"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>
      <path id="glint" d="M0 -15 Q2 -2 12 0 Q2 2 0 15 Q-2 2 -12 0 Q-2 -2 0 -15"/>
      <path id="star" d="M-3 -13 Q0 -18 3 -13 L6 -7 L13 -6 Q18 -5 14 -1 L9 4 L10 11 Q11 16 6 14 L0 11 L-6 14 Q-11 16 -10 11 L-9 4 L-14 -1 Q-18 -5 -13 -6 L-6 -7Z" fill="url(#gold)" stroke="#fff4bc" stroke-width="1.6"/>
      <g id="book-half">
        <path d="M300 421 Q197 380 110 377 Q101 377 107 387 L143 445 Q230 445 281 469 Q291 478 300 478Z" fill="#1a5046"/>
        <path d="M300 423 Q209 373 107 378 L148 435 Q233 434 284 461 Q292 468 300 468" fill="url(#violet)" stroke="#488b79" stroke-width="3" stroke-linejoin="round"/>
        <path d="M300 422 Q244 380 126 379 L148 421 Q251 424 300 451Z" fill="url(#edge)" stroke="#a4c5ad" stroke-width="2"/>
        <path d="M138 397 Q252 396 300 437 M145 410 Q252 409 300 445" fill="none" stroke="#fff" stroke-width="2"/>
        <path d="M300 424 Q239 376 123 385 L102 359 Q225 342 300 399Z" fill="#fff8e7" stroke="#a4c5ad" stroke-width="2"/>
        <path d="M300 426 C263 390 199 371 121 370 L92 333 C163 320 248 331 300 392Z" fill="url(#paper)" stroke="#fff" stroke-width="2.5"/>
        <path d="M135 343 Q197 339 250 368 M147 353 Q216 352 266 388 M180 363 Q226 367 247 380" stroke="#dbd5b7" stroke-width="4" fill="none" stroke-linecap="round"/>
      </g>
      <linearGradient id="turn-paper" x2=".3" y2="1">
        <stop stop-color="#fffef8"/><stop offset=".48" stop-color="#fff8e7"/>
        <stop offset=".84" stop-color="#dbd5b7"/><stop offset="1" stop-color="#85bda2"/>
      </linearGradient>
      <clipPath id="eye-window"><ellipse rx="20" ry="23"/></clipPath>
      <path id="heart" fill="#ff8cab" stroke="#fff" stroke-width="2"
        d="M0 14 C-30 -5 -10 -23 0 -10 C10 -23 30 -5 0 14Z"/>
      <g id="ear">
        <path d="M207 198 Q184 140 199 106 Q205 94 221 100 Q252 112 269 148Z" fill="url(#fur)" stroke="#d59d61" stroke-width="2"/>
        <path d="M213 171 Q201 136 210 117 Q228 120 248 148Z" fill="url(#inner-ear)"/>
      </g>
      <g id="foot">
        <ellipse rx="23" ry="19" fill="url(#paw)" stroke="#d59d61" stroke-width="2"/>
        <ellipse cy="4" rx="10" ry="7" fill="#ffbfcc"/>
        <circle cx="-10" cy="-5" r="3" fill="#ffbfcc"/><circle cy="-9" r="3" fill="#ffbfcc"/><circle cx="10" cy="-5" r="3" fill="#ffbfcc"/>
      </g>
      <g id="hand">
        <path d="M-21 14 Q-32 -10 -17 -20 Q-10 -28 -2 -24 Q6 -30 14 -23 Q27 -22 27 -4 Q28 22 7 27 Q-12 32 -21 14Z" fill="url(#paw)" stroke="#d59d61" stroke-width="2"/>
        <path d="M-4 -23 L-5 -16 M13 -22 L12 -16" fill="none" stroke="#d59d61" stroke-linecap="round" stroke-width="2.5"/>
      </g>
    </defs>

    <ellipse class="glow" cx="300" cy="263" rx="291" ry="256" fill="url(#aura)"/>
    <ellipse class="book-shadow" cx="301" cy="493" rx="186" ry="24" fill="url(#shadow)"/>
    <!-- 资料、问答气泡和纸飞机的飞行轨迹。 -->
    <g class="orbit" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
      <ellipse cx="300" cy="264" rx="242" ry="230" stroke-dasharray="2 10" opacity=".42"/>
      <path d="M111 423 C28 391 51 323 96 331 C128 339 97 375 66 337 Q41 306 108 271" stroke-dasharray="5 8" opacity=".8"/>
    </g>
    <g class="notes">
      <g transform="translate(148 263) rotate(-16) scale(.8)" class="trinket plane">
        <path d="M-37 -7 L45 -21 L-8 7 L-13 24Z" fill="#85bda2"/>
        <path d="M-37 -7 L45 -21 L-19 2Z M-8 7 L45 -21 L15 28Z" fill="white" stroke="#dbd5b7" stroke-width="1.4" stroke-linejoin="round"/>
        <path d="M-8 7 L2 16 L-13 24Z" fill="#488b79"/>
      </g>
    </g>
    <g class="sparkles" fill="white">
      <use href="#glint" x="158" y="94"/><use href="#glint" x="418" y="76" fill="#ffcb64"/>
      <use href="#glint" x="531" y="211"/><use href="#glint" x="490" y="305" fill="#f7b949"/>
      <use href="#glint" x="195" y="312" fill="#ffbf49"/><use href="#glint" x="339" y="66"/>
      <use href="#glint" x="54" y="246"/><use href="#glint" x="495" y="423"/>
      <circle cx="152" cy="220" r="4"/><circle cx="514" cy="279" r="4" fill="#85bda2"/>
      <circle cx="128" cy="443" r="5" fill="#a4c5ad"/><circle cx="277" cy="87" r="4"/>
    </g>

    <g class="summon">
      <ellipse class="light" cx="300" cy="344" rx="164" ry="117" fill="url(#page-light)"/>
      <g class="motes" fill="#fff">
        <g v-for="(offset, i) in [-124, 44, -60, 131, -95, 81, -30, 108]" :key="i"
          :style="{ '--i': i, '--drift': offset + 'px' }">
          <use href="#glint" x="300" y="376" :fill="i % 2 ? '#fff' : '#ffc955'"/>
        </g>
      </g>
    </g>
    <g class="arrival" @animationend.self="track">
      <g class="flight">
        <g class="bob">
          <g class="tail" fill="none" stroke-linecap="round">
            <path d="M345 313 Q423 329 446 269 Q456 228 425 228" stroke="#a4c5ad" stroke-width="39"/>
            <path d="M345 310 Q423 326 446 266 Q456 225 425 225" stroke="url(#paw)" stroke-width="36"/>
            <path d="M441 278 Q461 227 426 225" stroke="url(#violet)" stroke-width="36"/>
            <path d="M428 215 Q442 214 444 230" stroke="#a4c5ad" stroke-width="6"/>
          </g>
          <ellipse class="belly" cx="300" cy="280" rx="73" ry="64" fill="url(#fur)" stroke="#a4c5ad" stroke-width="2"/>
          <g class="foot"><use href="#foot" transform="translate(254 325) rotate(-24)"/></g>
          <g class="foot other"><use href="#foot" transform="translate(346 325) rotate(24)"/></g>
          <path d="M246 258 Q286 273 354 258 L346 286 Q302 307 253 284Z" fill="url(#violet)"/>
          <g class="pendant"><use href="#star" transform="translate(300 298) scale(.83)"/></g>
          <g class="head">
            <g class="ear"><use href="#ear"/></g>
            <g transform="translate(600 0) scale(-1 1)"><g class="ear other"><use href="#ear"/></g></g>
            <path d="M190 204 C193 171 232 128 282 130 Q274 120 275 113 Q297 115 307 127 Q321 114 334 115 L326 132 C369 136 404 167 410 202 C425 261 373 286 300 286 C220 286 174 259 190 204Z" fill="url(#fur)"/>
            <path d="M244 154 Q259 140 282 139" fill="none" stroke="white" stroke-width="8" stroke-linecap="round"/>
            <use href="#star" transform="translate(382 151) rotate(20) scale(.92)"/>
            <g ref="face" class="face">
              <ellipse cx="227" cy="237" rx="24" ry="15" fill="url(#blush)"/>
              <ellipse cx="373" cy="237" rx="24" ry="15" fill="url(#blush)"/>
              <g class="blink">
                <g v-for="x in [254, 346]" :key="x" class="eye" :transform="'translate(' + x + ' 214)'">
                  <ellipse rx="20" ry="23" fill="url(#socket)" stroke="#a4c5ad" stroke-width="1.8"/>
                  <g clip-path="url(#eye-window)">
                    <g class="pupil">
                      <ellipse rx="16" ry="19.5" fill="url(#iris)"/>
                      <ellipse cy="-3.5" rx="11.5" ry="14" fill="#183c35"/>
                      <ellipse cx="-5" cy="-8" rx="5.2" ry="6" fill="white"/>
                      <circle cx="6" cy="7" r="2.7" fill="#fff6ea"/>
                      <path d="M-6 14 Q0 17 6 14" fill="none" stroke="#a4c5ad" stroke-linecap="round" stroke-width="2"/>
                    </g>
                  </g>
                  <path d="M-19 -7 C-13 -30 13 -30 19 -7" stroke="#1a5046" stroke-width="3.3" fill="none" stroke-linecap="round"/>
                </g>
              </g>
              <path class="smiling-eyes" d="M238 218 Q254 193 270 218 M330 218 Q346 193 362 218"
                stroke="#1a5046" stroke-width="5" stroke-linecap="round" fill="none"/>
              <path d="M285 234 Q291 244 300 233 Q309 244 315 234" fill="none" stroke="#1a5046" stroke-width="4" stroke-linecap="round"/>
              <path d="M295 226 Q300 224 305 226 Q307 228 300 232 Q293 228 295 226" fill="#296859"/>
              <path d="M198 229 L216 232 M200 242 L218 240 M402 229 L384 232 M400 242 L382 240" stroke="#85bda2" stroke-width="2.7" stroke-linecap="round"/>
            </g>
            <g v-if="happy" class="hearts">
              <g><use href="#heart" x="355" y="128"/></g>
              <g><use href="#heart" x="362" y="138"/></g>
            </g>
            <ellipse class="pet-touch" cx="300" cy="200" rx="112" ry="87" fill="transparent" @pointerdown="pet"/>
          </g>
          <g class="paws">
            <g class="left"><use href="#hand" x="231" y="279"/></g>
            <g class="right"><use href="#hand" x="369" y="279"/></g>
          </g>
        </g>
      </g>
    </g>

    <!-- 两半书沿 x=300 镜像，共用同一条书脊。翻动的页片覆盖在书芯上。 -->
    <g class="book">
      <g class="binding">
        <g class="wing"><use href="#book-half"/></g>
        <g transform="translate(600 0) scale(-1 1)">
          <g class="wing">
            <use href="#book-half"/>
            <path class="ribbon" d="M205 408 Q173 416 192 474 L208 459 L224 470 Q203 419 222 412Z" fill="url(#gold)" stroke="#f8ae50" stroke-width="1.5"/>
          </g>
        </g>
        <path d="M300 380 L300 446" stroke="white" stroke-width="4" stroke-linecap="round"/>
        <g fill="url(#turn-paper)" stroke="#a4c5ad" stroke-width="2" stroke-linejoin="round">
          <path v-for="i in 4" :key="i" class="turn" :style="{ '--page': i - 1 }"
            d="M300 392 C340 319 404 287 458 283 L436 327 C377 347 328 381 300 426 Z"/>
        </g>
        <g class="gleam">
          <use href="#glint" x="276" y="368" fill="#ffcc56"/>
          <use href="#glint" x="352" y="350" fill="#fff"/>
        </g>
      </g>
    </g>

    <!-- 绕到下方时从书前经过，保持问卷和问号始终可见。 -->
    <g class="satellites">
      <g class="satellite" transform="translate(82 174)">
        <g class="trinket" transform="rotate(-18)">
          <rect x="-34" y="-43" width="72" height="88" rx="10" fill="#85bda2" transform="rotate(10)"/>
          <rect x="-39" y="-48" width="72" height="88" rx="10" fill="url(#paw)" stroke="white" stroke-width="3"/>
          <path d="M-23 -28 H15 M-23 -15 H4" fill="none" stroke="#a4c5ad" stroke-width="5" stroke-linecap="round"/>
          <circle cx="18" cy="24" r="21" fill="#54cfbd" stroke="white" stroke-width="4"/>
          <path d="M9 24 L16 31 L28 17" stroke="white" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
        </g>
      </g>
      <g class="satellite" transform="translate(508 92)">
        <g class="trinket" transform="rotate(12)">
          <path d="M-42 -1 C-42 -52 44 -52 44 -1 Q44 34 1 36 L-24 50 L-22 32 Q-42 22 -42 -1Z" fill="url(#violet)" stroke="#dbd5b7" stroke-width="3"/>
          <path d="M-11 -11 C-10 -26 14 -25 13 -11 C12 -2 0 -4 0 5" fill="none" stroke="white" stroke-width="7" stroke-linecap="round"/>
          <circle cy="17" r="4" fill="white"/>
        </g>
      </g>
    </g>
  </svg>
</template>

<style scoped>
.spirit {
  --x: 0;
  --y: 0;
  --open-at: 1.62s;
  --open-time: 1.08s;
  --float-at: calc(var(--open-at) + var(--open-time));
  --emerge-time: 1.65s;
  --orbit-at: calc(var(--float-at) + var(--emerge-time));
  display: block;
  width: 100%;
  max-width: 670px;
  margin-inline: auto;
  color: #488b79;
  pointer-events: none;
  overflow: visible;
}
/* 书脊先亮起，星光沿两侧散开，猫咪在书完全展开后升起。 */
.light, .motes g { opacity: 0; transform-origin: 300px 376px; }
.light { animation: illuminate 2.15s ease-out calc(var(--float-at) - .35s); }
.motes g { animation: drift-up 1.65s ease-out calc(var(--float-at) - .28s + var(--i) * .105s); }
.arrival {
  transform-origin: 300px 355px;
  animation: emerge var(--emerge-time) ease-out var(--float-at) backwards;
}
@keyframes illuminate {
  0% { opacity: 0; transform: scale(.35); }
  40% { opacity: 1; transform: scale(1.2) translateY(-35px); }
  100% { opacity: 0; transform: scale(1.45) translateY(-80px); }
}
@keyframes drift-up {
  0% { opacity: 0; transform: scale(.2); }
  30% { opacity: 1; }
  60% { opacity: .93; transform: translate(var(--drift), -135px) scale(.86); }
  100% { opacity: 0; transform: translate(calc(var(--drift) * 1.25), -254px) scale(.25); }
}
@keyframes emerge {
  0% { opacity: 0; visibility: hidden; transform: translateY(82px) scale(.65) rotate(-6deg); }
  45% { opacity: .7; transform: translateY(16px) scale(.93) rotate(-2deg); }
  75% { opacity: 1; transform: translateY(-9px) scale(1.02) rotate(1deg); }
  100% { opacity: 1; visibility: visible; transform: none; }
}
.flight {
  transform: translate(calc(var(--x) * 49px), calc(var(--y) * 24px)) rotate(calc(var(--x) * 3deg));
  transform-origin: 300px 245px;
  transition: transform .68s cubic-bezier(.18,.78,.35,1.1);
}
.head {
  transform-origin: 300px 262px;
  transform: translate(calc(var(--x) * 6px), calc(var(--y) * 4px)) rotate(calc(var(--x) * 3deg));
  transition: transform .38s cubic-bezier(.2,.85,.4,1.25);
}
.face {
  transform: translate(calc(var(--x) * 8px), calc(var(--y) * 6px));
  transition: transform .22s ease-out;
}
.pupil {
  transform: translate(calc(var(--look-x, 0) * 8.5px), calc(var(--look-y, 0) * 7px));
  transition: transform .09s ease-out;
}
.ear { transform-origin: 225px 162px; animation: listen 6.3s ease-in-out infinite; }
.ear.other { animation-delay: -2.6s; }
.tail { transform-origin: 352px 309px; animation: swish 4.7s ease-in-out infinite; }
.belly { transform-origin: 300px 288px; animation: breathe 3.7s ease-in-out infinite; }
.foot { transform-origin: 274px 300px; animation: kick 3.9s ease-in-out infinite; }
.foot.other { transform-origin: 326px 300px; animation-delay: -1.85s; }
.pendant { transform-origin: 300px 285px; animation: swing 2.8s ease-in-out infinite alternate; }
.bob { transform-origin: 300px 260px; animation: hover-cat 5.7s ease-in-out infinite; }
/* 眼皮和裁剪窗口同步闭合，瞳孔始终保持原来的比例。 */
#eye-window ellipse, .eye > ellipse, .eye > path {
  transform-origin: 0 0;
  animation: blink 6.4s ease-in-out var(--float-at) infinite;
}
.eye > path { vector-effect: non-scaling-stroke; }
.spirit:not([data-tracking]) .pupil { animation: glance 9s ease-in-out var(--float-at) infinite; }
.paws > g { transition: transform .36s cubic-bezier(.22,1.45,.42,1); }
.pet-touch { pointer-events: visiblePainted; cursor: pointer; }
.smiling-eyes, .happy .blink { opacity: 0; }
.happy .smiling-eyes { opacity: 1; }
.happy .head { animation: nuzzle .85s ease-in-out; }
.hearts g { transform-origin: 355px 128px; animation: love 1s ease-out both; }
.hearts g + g { animation-delay: .15s; --side: 45px; }
@keyframes listen {
  0%, 40%, 53%, 100% { transform: rotate(0); }
  43%, 49% { transform: rotate(-14deg); }
  46% { transform: rotate(4deg); }
}
@keyframes hover-cat {
  0%, 100% { transform: translate(0, 1px) rotate(-1.5deg); }
  43% { transform: translate(-4px, -13px) rotate(1.5deg); }
  75% { transform: translate(3px, -3px) rotate(.5deg); }
}
@keyframes breathe { 50% { transform: scale(1.035, 1.045); } }
@keyframes kick { 50% { transform: rotate(11deg) translateY(4px); } }
@keyframes swing { from { transform: rotate(-10deg); } to { transform: rotate(10deg); } }
@keyframes nuzzle {
  28% { transform: translateY(6px) rotate(-7deg); }
  65% { transform: translateY(-5px) rotate(6deg); }
}
@keyframes love {
  0% { opacity: 0; transform: scale(.3); }
  30% { opacity: 1; transform: translate(8px, -30px) scale(.95); }
  100% { opacity: 0; transform: translate(var(--side, -12px), -88px) scale(.65); }
}
/* 近处纸飞机和远处星点沿相反方向移动，三个小物件各自起伏。 */
.notes, .orbit, .sparkles { transition: transform .85s ease-out; }
.orbit { transform: translate(calc(var(--x) * -6px), calc(var(--y) * -4px)); }
.sparkles { transform: translate(calc(var(--x) * -16px), calc(var(--y) * -12px)); }
.notes { transform: translate(calc(var(--x) * 11px), calc(var(--y) * 8px)); }
.trinket { animation: float-note 5.6s ease-in-out infinite alternate; }
.plane { animation: glide 7.6s ease-in-out infinite; }
.orbit, .notes, .satellites { animation: reveal .8s ease-out var(--orbit-at) backwards; }
.satellite:last-child .trinket { animation-duration: 4s; animation-delay: -3s; }
@keyframes reveal { from { opacity: 0; } to { opacity: 1; } }
/* 静态模式和不支持运动路径的浏览器直接使用 SVG 的左右定位。 */
@supports (offset-path: ellipse(242px 230px at 300px 264px) view-box) {
  @media (prefers-reduced-motion: no-preference) {
    .satellite {
      --start: 56%;
      transform: none;
      offset-path: ellipse(242px 230px at 300px 264px) view-box;
      offset-anchor: 0px 0px;
      offset-rotate: 0deg;
      animation: circle 24s linear var(--orbit-at) infinite backwards;
    }
    .satellite:last-child { --start: 89%; }
  }
}
@keyframes circle {
  from { offset-distance: var(--start); }
  to { offset-distance: calc(var(--start) + 100%); }
}
@keyframes float-note {
  from { translate: -4px 8px; rotate: -4deg; }
  to { translate: 4px -11px; rotate: 4deg; }
}
@keyframes glide {
  0%, 100% { translate: -7px 9px; rotate: 2deg; }
  48% { translate: 11px -9px; rotate: -5deg; }
  70% { translate: 8px -4px; rotate: 3deg; }
}
/* 开场只播放一次。书页、封面和整本书各自变换，漂浮始终以原坐标为中心。 */
.book {
  transform-origin: 300px 420px;
  animation: settle-book var(--open-time) ease-in-out var(--open-at) backwards,
    float-book 4.8s ease-in-out var(--float-at) infinite;
}
@keyframes settle-book {
  from { translate: 22px -147px; scale: 1.72; }
  to { translate: 0 0; scale: 1; }
}
.binding, .wing { transform-origin: 300px 420px; }
.binding { animation: swivel var(--float-at) ease-in-out backwards; }
.wing { animation: unfold var(--open-time) ease-in-out var(--open-at) backwards; }
.ribbon {
  transform-origin: 204px 410px;
  animation: flutter 1.05s ease-in-out calc(var(--open-at) + .16s);
}
.turn {
  opacity: 0;
  animation: page-turn .8s linear calc(.1s + var(--page) * .24s);
}
/* 不支持 CSS 路径插值时，仍可用投影变换让页面绕书脊翻到左边。 */
@supports not (d: path('M0 0 L1 1')) {
  .turn { transform-origin: 300px 420px; animation-name: page-pivot; }
}
@keyframes page-pivot {
  0% { transform: scaleX(1) skewY(0deg); opacity: 0; }
  15%, 85% { opacity: 1; }
  50% { transform: scaleX(0) skewY(-21deg); }
  100% { transform: scaleX(-1) skewY(0deg); opacity: 0; }
}
.gleam {
  transform-origin: 300px 382px;
  animation: glimmer .8s ease-out 2.02s backwards;
}
.book-shadow {
  transform-origin: 300px 493px;
  animation: widen-shadow var(--open-time) ease-in-out var(--open-at) backwards,
    pulse-shadow 4.8s ease-in-out var(--float-at) infinite;
}
/* 锁住页根的两个端点，让外页角稍晚越过书脊，表现纸张的弯曲。 */
@keyframes page-turn {
  0% {
    opacity: 0;
    d: path('M300 392 C340 319 404 287 458 283 L436 327 C377 347 328 381 300 426 Z');
  }
  12% {
    opacity: 1;
    d: path('M300 392 C332 312 393 278 451 270 L433 316 C373 337 324 375 300 426 Z');
  }
  31% { d: path('M300 392 C302 313 348 260 406 239 L397 285 C346 310 304 363 300 426 Z'); }
  49% { d: path('M300 392 C267 321 284 262 325 222 L339 268 C301 305 280 361 300 426 Z'); }
  64% { d: path('M300 392 C278 311 234 266 243 225 L267 269 C250 306 285 349 300 426 Z'); }
  82% { d: path('M300 392 C261 317 191 280 166 246 L190 291 C214 327 275 372 300 426 Z'); }
  95% {
    opacity: 1;
    d: path('M300 392 C260 319 196 287 142 283 L164 327 C223 347 272 381 300 426 Z');
  }
  100% {
    opacity: 0;
    d: path('M300 392 C260 319 196 287 142 283 L164 327 C223 347 272 381 300 426 Z');
  }
}
@keyframes swivel {
  0% { transform: translateY(24px) rotate(-9deg) scale(.88); }
  60% { transform: translateY(19px) rotate(-21deg) scale(.9); }
  85% { transform: translateY(-5px) rotate(5deg) scale(1.025); }
  100% { transform: translateY(0) rotate(0) scale(1); }
}
@keyframes unfold {
  from { transform: matrix(.76,.24,0,1,0,0); }
  70% { transform: matrix(1.015,-.035,0,1,0,0); }
  to { transform: matrix(1,0,0,1,0,0); }
}
@keyframes flutter {
  35% { transform: rotate(-20deg); }
  72% { transform: rotate(10deg); }
}
@keyframes glimmer {
  from { opacity: 0; transform: scale(.4); }
  52% { opacity: 1; transform: scale(1.35); }
  to { opacity: 1; transform: scale(1); }
}
@keyframes float-book {
  0%, 100% { transform: translateY(0); }
  50% { transform: translateY(-12px); }
}
@keyframes widen-shadow {
  from { transform: scaleX(1.28); opacity: .44; }
  to { transform: scaleX(1); opacity: 1; }
}
@keyframes pulse-shadow { 50% { transform: scaleX(.9); opacity: .65; } }
.trinket { transform-box: fill-box; transform-origin: center; filter: drop-shadow(0 8px 8px #29685933); }
.sparkles > * { animation: shine 2.8s ease-in-out infinite alternate; }
.sparkles > :nth-child(2n) { animation-delay: -1.4s; }
.sparkles > :nth-child(3n) { animation-delay: -2.3s; }
:global(.auth-layout:has(input[type=password]:focus) .spirit .flight) { transform: translateY(8px); }
:global(.auth-layout:has(input[type=password]:focus) .spirit .head) { transform: none; }
:global(.auth-layout:has(input[type=password]:focus) .spirit .face) { transform: none; }
:global(.auth-layout:has(input[type=password]:focus) .spirit .left) { transform: translate(24px,-65px); }
:global(.auth-layout:has(input[type=password]:focus) .spirit .right) { transform: translate(-24px,-65px); }
@keyframes swish {
  0%, 100% { transform: rotate(-6deg); }
  35% { transform: rotate(12deg) scale(1.04,.88); }
  68% { transform: rotate(-9deg); }
  83% { transform: rotate(2deg); }
}
@keyframes blink {
  0%, 42%, 46%, 90%, 94%, 100% { transform: scaleY(1); }
  43.6%, 44.4%, 91.6%, 92.4% { transform: scaleY(.025); }
}
@keyframes glance {
  0%, 34%, 47%, 75%, 87%, 100% { translate: 0 0; }
  37%, 44% { translate: -6px 2px; }
  78%, 84% { translate: 5px -4px; }
}
@keyframes shine { from { opacity: .2; } to { opacity: 1; } }
.glow { opacity: .45; }
:global([data-workspace=dark] .glow) { opacity: .16; }
@media (max-width: 760px) {
  /* 窄屏上下紧邻标题和表单，收小图标并给表单上方留出间隙。 */
  .satellites, .orbit { translate: 0 -12px; }
  .satellite .trinket { scale: .72; animation: none; }
}
/* 进入工作区直接延续漂浮和跟随效果，不重放登录开场。 */
.companion.spirit { --open-at: 0s; --open-time: 0s; --emerge-time: 0s; }
.companion :is(.turn, .gleam, .summon, .book-shadow, .notes, .satellites, .orbit) { display: none; }
.companion .eye > path { vector-effect: none; }
.companion .glow { opacity: .15; }
@media (prefers-reduced-motion: reduce) {
  .spirit * { animation: none !important; transition: none !important; }
  .pet-touch { pointer-events: none; }
}
</style>
