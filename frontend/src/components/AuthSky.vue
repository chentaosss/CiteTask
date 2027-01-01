<script setup lang="ts">
// 横纵坐标为页面百分比，第三项为星芒宽度。位置固定，切换表单时星空不会跳动。
const stars = [
  [4, 22, 13], [12, 13, 8], [19, 20, 19], [28, 15, 9], [36, 24, 8],
  [42, 10, 14], [49, 17, 8], [55, 26, 17], [61, 7, 8], [67, 17, 20],
  [75, 11, 10], [81, 22, 8], [87, 15, 14], [95, 8, 9], [97, 29, 16],
  [7, 32, 9], [3, 46, 17], [8, 60, 8], [17, 71, 12], [26, 78, 8],
  [41, 74, 16], [52, 66, 8], [54, 45, 12], [49, 82, 9], [97, 56, 11],
]
</script>

<template>
  <div class="sky" aria-hidden="true">
    <svg class="dust" width="100%" height="100%">
      <defs>
        <pattern id="stardust" width="337" height="263" patternUnits="userSpaceOnUse" fill="white">
          <circle cx="19" cy="93" r="1.2"/><circle cx="104" cy="147" r="1.8"/>
          <circle cx="48" cy="231" r="1.4"/><circle cx="132" cy="26" r="1"/>
          <circle cx="199" cy="69" r="1.6"/><circle cx="246" cy="204" r="1.3"/>
          <circle cx="285" cy="123" r="1"/><circle cx="311" cy="41" r="1.5"/>
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill="url(#stardust)"/>
    </svg>
    <svg v-for="([x, y, size], index) in stars" :key="index" class="star" viewBox="-10 -12 20 24"
      :style="{ left: x + '%', top: y + '%', width: size + 'px', animationDelay: -index * 1.73 + 's' }">
      <path fill="currentColor" d="M0 -12 Q1 -1 10 0 Q1 1 0 12 Q-1 1 -10 0 Q-1 -1 0 -12"/>
    </svg>
    <svg class="clouds" viewBox="0 0 1600 410" preserveAspectRatio="none">
      <defs>
        <linearGradient id="sky-back" x2="0" y2="1">
          <stop stop-color="#fff" stop-opacity=".84"/>
          <stop offset="1" stop-color="#e6e7cb" stop-opacity=".65"/>
        </linearGradient>
        <linearGradient id="sky-front" x2="0" y2="1">
          <stop stop-color="#b4d3b8"/>
          <stop offset="1" stop-color="#8abb9f"/>
        </linearGradient>
        <linearGradient id="sky-middle" x2="0" y2="1">
          <stop stop-color="#dbe8d3"/>
          <stop offset="1" stop-color="#c8deca"/>
        </linearGradient>
      </defs>
      <path fill="url(#sky-back)" d="M0 24Q121-14 147 101Q211 85 233 144Q300 123 327 200Q437 161 471 252Q520 212 575 252Q670 169 769 238Q831 152 923 206Q988 113 1060 173Q1101 94 1190 120Q1266 16 1390 97Q1432 34 1499 54Q1540 -1 1600 14V410H0Z"/>
      <path fill="url(#sky-middle)" opacity=".86" d="M0 156Q90 110 163 211Q252 173 285 275Q358 242 417 291Q504 250 548 306Q623 277 692 302Q785 223 850 261Q900 201 1006 243Q1063 195 1156 210Q1289 95 1376 206Q1417 144 1482 174Q1516 104 1600 105V410H0Z"/>
      <path fill="url(#sky-front)" d="M0 217Q118 185 166 302Q263 262 299 351Q403 300 492 373Q581 338 664 366Q769 287 875 353Q950 290 1008 322Q1080 215 1201 307Q1280 262 1352 309Q1412 214 1490 256Q1527 183 1600 193V410H0Z"/>
    </svg>
  </div>
</template>

<style scoped>
.sky {
  position: absolute;
  inset: 0;
  z-index: -1;
  overflow: hidden;
  pointer-events: none;
  background: radial-gradient(circle, color-mix(in srgb,var(--accent) 13%,transparent) .85px, transparent 1px) 0 0 / 22px 22px;
}
.dust { opacity: .35; }
.star {
  position: absolute;
  color: #70ae94;
  opacity: .75;
  filter: drop-shadow(0 0 4px #fff);
  animation: twinkle 4.9s ease-in-out infinite;
}
.star:nth-child(3n) { animation-duration: 3.6s; }
.star:nth-child(4n) { color: #ecac4a; animation-duration: 6.2s; }
@keyframes twinkle {
  0%, 100% { opacity: .23; transform: scale(.55); }
  40% { opacity: .68; transform: scale(.85); }
  56% { opacity: 1; transform: scale(1.17); }
  75% { opacity: .52; transform: scale(.76); }
}
/* 云层比视口宽，两端留出漂移距离，底边始终藏在画面之外。 */
.clouds {
  position: absolute;
  width: 120%;
  height: 32%;
  left: -10%;
  bottom: -2%;
}
.clouds path {
  --travel: 5%;
  animation: drift 26s ease-in-out -11s infinite alternate, rise 9s ease-in-out infinite alternate;
}
.clouds path:nth-of-type(2) {
  --travel: 6%;
  animation-duration: 20s, 7s;
  animation-delay: -31s, -4s;
}
.clouds path:last-child {
  --travel: 7.5%;
  animation-duration: 16s, 5s;
  animation-delay: -6s, -8s;
}
@keyframes drift {
  from { transform: translateX(calc(-1 * var(--travel))); }
  to { transform: translateX(var(--travel)); }
}
@keyframes rise { from { translate: 0 0; } to { translate: 0 -2.4%; } }
@media (max-width: 760px) {
  .clouds { height: 31%; width: 184%; left: -42%; }
  .star:nth-child(3n) { display: none; }
}
:global([data-workspace=dark] .sky .clouds) { opacity: .13; }
:global([data-workspace=dark] .sky .star) { filter: none; }
@media (prefers-reduced-motion: reduce) {
  .star, .clouds path { animation: none; }
}
</style>
