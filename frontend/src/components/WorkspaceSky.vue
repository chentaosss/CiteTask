<script setup lang="ts">
import BookSpirit from './BookSpirit.vue'
</script>

<template>
  <div class="campus" aria-hidden="true">
    <svg viewBox="0 0 400 184" fill="none">
      <defs>
        <linearGradient id="morning">
          <stop stop-color="var(--haze)" stop-opacity="0"/>
          <stop offset=".36" stop-color="var(--haze)" />
        </linearGradient>
        <g id="fir">
          <path d="M0 0C-15 39-11 55 0 55S13 40 0 0" fill="currentColor"/>
          <path d="M0 63V20m-5 15 5 6 5-10m-5 19 6-7" stroke="var(--pine)" stroke-width="1.3"/>
        </g>
        <g id="hall" stroke="var(--pine)" stroke-width="1.5" stroke-linejoin="round">
          <path d="M0 0h57v44H0z" fill="#f8ecd2"/>
          <path d="M-5 1 4-14h50l6 15Z" fill="var(--roof)"/>
          <path v-for="x in [6,18,30,42]" :key="x" :transform="'translate('+x+' 0)'"
            d="M0 18V9a3 3 0 0 1 6 0v9ZM0 39V28a3 3 0 0 1 6 0v11Z" fill="#659990"/>
        </g>
      </defs>
      <circle cx="240" cy="91" r="68" fill="var(--sun)"/>
      <circle cx="240" cy="91" r="78" stroke="var(--sun)" stroke-dasharray="2 5" />
      <g stroke="var(--pine)" stroke-linecap="round" stroke-width="1.4">
        <path d="M182 51q6-1 10 4 2-7 9-8m-1-13q4-1 7 2 2-5 6-5M335 72q4-2 8 2 2-6 7-6"/>
        <path d="M217 73h37m-45 6h17m87 9h46m4 0h7m-34 5h13" opacity=".55"/>
      </g>
      <path fill="url(#morning)" d="M0 184q43-59 97-56c70 3 92-41 143-36s52 38 104 26q35-10 56-5v71Z"/>
      <path fill="var(--mid)" d="M44 184Q182 93 300 141q75-50 100-43v86Z"/>
      <use href="#fir" x="211" y="101" color="#78a18c"/>
      <use href="#hall" x="222" y="130"/>
      <use href="#hall" x="313" y="130"/>
      <g stroke="var(--pine)" stroke-width="1.7" stroke-linejoin="round">
        <path d="M277 174V81h37v93Z" fill="#f9ecca"/>
        <path d="M304 82h10v92h-10z" stroke="none" fill="#d8c99c"/>
        <path d="M295 29v23M295 29l14 4-14 5" fill="#e99444"/>
        <path d="M272 82l23-36 24 36Z" fill="var(--roof)"/>
        <path d="m295 46 8 36m-17 0 9-36M273 114h45v5h-45z" fill="#f9ecca"/>
        <circle cx="295.5" cy="98" r="11" fill="#fffcf0"/>
        <path d="M295.5 91v7l6 2" stroke-linecap="round"/>
        <path d="M286 143v-12a4 4 0 0 1 8 0v12ZM298 143v-12a4 4 0 0 1 8 0v12Z" fill="#659990"/>
      </g>
      <use href="#fir" x="225" y="117" color="#508674"/>
      <use href="#fir" x="361" y="109" color="#6f9f82"/>
      <use href="#fir" x="378" y="91" color="#438372"/>
      <use href="#fir" x="390" y="121" color="#8abd94"/>
      <path d="M80 184q36-11 72-15 5-18 25-13 9-18 26-3 24-6 37 9 32-18 60-8 12-14 27-7 20-18 36 6 18-13 37-2v33Z" fill="var(--grove)"/>
      <path d="M122 184q89-28 198-3m-93 3q110-30 173-17" stroke="var(--pine)" stroke-width="1.4"/>
      <path d="M165 184q53-20 116 0m41 0q42-16 78-10" fill="var(--pine)"/>
    </svg>
    <BookSpirit class="companion" />
  </div>
</template>

<style scoped>
.campus {
  --sun: light-dark(#ffdb94,#e9b86a);
  --haze: light-dark(#e3e8d1,#414e43);
  --mid: light-dark(#c3dac4,#456858);
  --grove: light-dark(#82ac8d,#347869);
  --pine: light-dark(#285e50,#143a33);
  --roof: #dc8754;
  position: relative; align-self: end; margin: 0 14px -1px 0;
}
.campus > svg { display: block; width: 100%; mask-image: linear-gradient(to left, transparent, #000 7%); }
@media (max-width: 650px) { .campus { margin-right: 7px; } }
.campus .companion { position: absolute; width: 45%; left: 8%; bottom: 5%; }
</style>
