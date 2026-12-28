<script setup lang="ts">
// 固定坐标，切换面板时星空不会重新随机排列。
const stars = Array.from({ length: 128 }, (_, i) => ({
  x: ((i * 229 + 17) % 997) / 10, y: ((i * i * 37 + 53 * i + 83) % 1013) / 12,
  size: i % 13 === 0 ? 8 + i % 6 : 1 + i % 3 * .55,
}))
</script>

<template>
  <div class="sky" aria-hidden="true">
    <div class="star-field">
      <i v-for="(s,i) in stars" :key="i" :class="{ star: i % 13 === 0 }"
        :style="{ left:s.x+'%', top:s.y+'%', width:s.size+'px', animationDelay: -(i % 23)*.3+'s' }" />
    </div>
    <svg class="moon" viewBox="0 0 90 90">
      <path d="M61 12A34 34 0 1 0 77 60 31 31 0 0 1 61 12Z" fill="currentColor"/>
      <path d="M69 21q1 9 8 10-7 1-8 10-1-9-8-10 7-1 8-10M49 36q1 6 6 7-5 1-6 7-1-6-6-7 5-1 6-7" fill="currentColor"/>
    </svg>
    <svg class="constellation" viewBox="0 0 200 100" fill="none">
      <path d="m9 64 34-19 39 14 30-32 28 46 48-22-9-42-67 18" stroke="currentColor" opacity=".4"/>
      <g fill="currentColor">
        <circle cx="9" cy="64" r="2"/><circle cx="43" cy="45" r="3"/><circle cx="82" cy="59" r="2"/>
        <circle cx="112" cy="27" r="3"/><circle cx="140" cy="73" r="2.5"/><circle cx="188" cy="51" r="2"/>
        <circle cx="179" cy="9" r="3"/>
      </g>
    </svg>
    <b class="meteor"></b><b class="meteor second"></b>
    <svg class="clouds" viewBox="0 0 1200 380" preserveAspectRatio="none">
      <defs>
        <linearGradient id="far-cloud" x2="0" y2="1">
          <stop stop-color="currentColor" stop-opacity=".64"/><stop offset=".56" stop-color="currentColor" stop-opacity="0"/>
        </linearGradient>
        <linearGradient id="near-cloud" x2="0" y2="1">
          <stop stop-color="var(--cloud)"/><stop offset=".85" stop-color="var(--canvas)"/>
        </linearGradient>
      </defs>
      <path fill="url(#far-cloud)" d="M-60 29Q12-4 50 56Q90 42 116 87Q139 78 166 101Q230 69 275 129Q349 103 395 154Q473 123 546 208H710Q762 132 827 154Q875 78 967 111Q981 80 1020 85Q1046 39 1102 51Q1152 0 1260 18V390H-60Z"/>
      <path fill="url(#far-cloud)" d="M-60 34Q8 43 23 95Q78 76 107 130Q164 111 206 165Q267 128 327 179L493 225H768Q805 142 921 158Q957 129 1001 135Q1040 97 1094 101Q1101 74 1140 78Q1181 15 1260 49V390H-60Z"/>
      <path fill="url(#near-cloud)" opacity=".56" d="M-60 96Q10 71 53 144Q124 128 155 195Q245 130 324 213L568 288 897 200Q951 150 1051 164Q1087 117 1141 123Q1200 68 1260 88V390H-60Z"/>
      <path fill="url(#near-cloud)" d="M-60 124Q10 114 40 164Q98 152 133 215Q161 193 209 203Q258 168 345 258L838 280Q903 196 967 218Q1016 175 1078 188Q1104 152 1149 158Q1184 105 1260 139V390H-60Z"/>
      <path fill="var(--canvas)" opacity=".6" d="M-60 211Q27 145 94 234Q175 211 219 272L594 350 1021 268Q1080 201 1127 230Q1164 168 1260 201V390H-60Z"/>
    </svg>
  </div>
</template>

<style scoped>
.sky { position: absolute; inset: 0 0 auto; height: clamp(475px, 70vh, 680px); overflow: hidden; pointer-events: none; z-index: -1;
  --cloud: light-dark(#ece7ff,#302954);
  color: light-dark(#fff,#9284df);
  background:
    radial-gradient(ellipse at 50% 32%, light-dark(#fbf9ffd9,#6043aa80), transparent 45%),
    radial-gradient(ellipse at 0 50%, light-dark(#bcdcff,#44458b) 0, transparent 56%),
    radial-gradient(ellipse at 97% 46%, light-dark(#dbccff,#593781), transparent 54%),
    linear-gradient(light-dark(#e9e9ff,#151629),light-dark(#efe6ff,#24204b) 55%,var(--canvas) 95%);
  mask-image: linear-gradient(#000 0 60%,transparent 99%);
}
.star-field { position: absolute; inset: 0; mask-image: radial-gradient(ellipse 290px 105px at 50% 48%, transparent 44%, black); }
.sky i { position: absolute; aspect-ratio: 1; background: #fff; border-radius: 50%; opacity: .65; animation: shimmer 4s ease-in-out infinite; }
.sky .star { clip-path: polygon(50% 0,59% 35%,72% 45%,100% 50%,68% 58%,58% 71%,50% 100%,42% 69%,32% 57%,0 50%,34% 42%,43% 32%); }
.sky .star:nth-child(odd) { background: light-dark(#aba0ec,#ffe4a7); }
.moon,.constellation,.clouds { position: absolute; }
.moon { width: clamp(37px,4.7vw,76px); left: 12%; top: 22%; color: light-dark(#fff,#fff2d2); filter: drop-shadow(0 0 14px #fff5c952); }
.constellation { width: 16%; right: 9%; top: 19%; color: light-dark(#897bce,#e5dfff); opacity: .72; }
.clouds { left: -1%; width: 102%; height: 68%; bottom: 0; overflow: visible; }
.clouds path { animation: drift 35s ease-in-out infinite alternate; }
.clouds path:nth-child(even) { animation-delay: -24s; animation-direction: alternate-reverse; }
.meteor { position: absolute; left: 30%; top: 18%; width: 9%; height: 1px; transform: rotate(-31deg); transform-origin: left;
  background: linear-gradient(90deg, #fff, transparent); animation: fly 9s ease-out infinite; }
.second { left: 73%; top: 39%; animation-delay: -4s; width: 14%; }
@keyframes shimmer { 0%,100% { opacity: .28; } 50% { opacity: .94; scale: 1.12; } }
@keyframes drift { from { transform: translateX(-20px); } to { transform: translateX(25px); } }
@keyframes fly { 0% { translate: 60% -40px; opacity: 0; } 11% { opacity: .84; } 26%,100% { translate: -90% 60px; opacity: 0; } }
@media(max-width:760px) {
  .moon { left: 6%; }
  .constellation { width: 22%; right: 3%; }
}
</style>
