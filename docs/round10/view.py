"""离线逐题浏览器，不调用模型，不请求服务器。"""
import csv
import json
from lock import base,read

template = r"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>第十轮 · 逐题复核</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#f4f6f5;color:#172c35;font:15px/1.65 system-ui,"Microsoft Yahei",sans-serif}
main{max-width:1240px;margin:auto;padding:30px}
h1,h2,p{margin:0}h1{font-size:30px;letter-spacing:.03em}h2{font-size:21px;line-height:1.5}small,.hint,dt{color:#506773}
header,nav,.tools,.pager{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:10px}
nav{display:grid;align-items:stretch;grid-template-columns:repeat(5,1fr);margin:24px 0 14px}
button,input,select{background:white;border:1px solid #cad5d7;min-height:41px;font:inherit;color:inherit;padding:7px 12px;border-radius:7px}
button,select{cursor:pointer}button:hover{border-color:#126755;background:#e7f3ee}
button:disabled{opacity:.5;cursor:default}
button:focus-visible,input:focus-visible,select:focus-visible{outline:3px solid #4f8bbb;outline-offset:1px}
nav button{text-align:left;display:grid;gap:4px;padding:13px 15px}
nav strong{font-size:22px;display:flex;align-items:baseline;justify-content:space-between;flex-wrap:wrap;gap:2px 6px;font-variant-numeric:tabular-nums}
nav button[aria-pressed=true]{background:#104f49;color:#fff;border-color:#104f49}
nav em{font:600 16px system-ui}nav span{display:block;height:5px;border-radius:4px;background:#d4dfde;overflow:hidden}
nav i{display:block;height:100%;background:#53b39b}
.tools{margin-bottom:14px}.tools input{flex:1;min-width:160px}
.layout{display:grid;grid-template-columns: 39% 1fr;border-radius:12px;border:1px solid #d4dddf;background:white;overflow:hidden}
#matches,article{height:clamp(480px,66vh,880px);overflow:auto;overscroll-behavior:contain}
#matches{border-right:1px solid #d4dddf}
#matches button{display:block;width:100%;text-align:left;border:none;border-radius:0;border-bottom:1px solid #e5ebeb;padding:13px 16px}
#matches button.active{box-shadow:inset 4px 0 #146254;background:#e8f4ef}
#matches b{margin-right:12px;font-weight:600}
#matches p{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden;overflow-wrap:anywhere;margin-top:4px}
.good{color:#096650}.bad{color:#a23c24}.pager{font-size:14px;margin-top:12px}
article{padding:24px 30px;overflow-wrap:anywhere}
article h2{margin:10px 0 16px}
article h3{font-size:16px;margin:20px 0 10px;border-bottom:1px solid #d4dddf;padding-bottom:7px}
dl{display:grid;grid-template-columns:92px 1fr;gap:9px;margin:0}
dd{margin:0;white-space:pre-wrap}dt{font-size:14px}
article .quote{background:#f3f7f6;padding:12px 16px;white-space:pre-wrap;border-radius:6px}
.notes{border-left:3px solid #da9e45;background:#fff7e9;padding:10px 14px;margin:16px 0}
footer{margin:16px 0 0;font-size:13px;color:#506773}
@media(max-width:1100px){main{padding:15px}nav{grid-template-columns:1fr 1fr;margin-top:16px}nav button{padding:9px 12px}nav strong{font-size:17px}nav em{font-size:14px}nav button:first-child{grid-column:1/-1}.tools input{flex-basis:100%}.tools select{flex:auto}.layout{display:block}#matches{height:230px;border-bottom:1px solid #bbcaca}article{height:auto;padding:18px 14px}dl{grid-template-columns:72px 1fr}.pager{justify-content:center}}
</style>
<main>
<header><h1>第十轮 · 逐题复核</h1><span class="hint">本地模型　/　冻结版本　/　严格判分</span></header>
<nav aria-label="按批次筛选"></nav>
<div class="tools">
<input id="query" aria-label="搜索题目" type="search" placeholder="搜索题号、问句、答复或引用段号">
<select id="filter" aria-label="筛选结果"><option>全部结果</option><option>未通过</option><option>回退</option><option>修复</option><option>通过</option><option>未正确拒答</option><option>跨源引用</option></select>
<select id="sort" aria-label="排序"><option>题库顺序</option><option>耗时从高到低</option></select>
<button id="reset">重置</button>
</div>
<div class="layout"><div id="matches" aria-label="匹配问题"></div><article aria-live="polite"></article></div>
<div class="pager"><div id="count" role="status"></div><div><button id="prev">上一页</button> <button id="next">下一页</button></div></div>
<footer>新题复测的上轮为本轮首次作答，追加首测没有上轮成绩。各批次使用各自的资料编号。空白检索记录表示该评测器未记录此阶段，或该请求未进入该阶段。第九轮与独立题允许同文件的附加引用，早期题沿用原套件要求。复核备注不修改原分。跨轮同名题号可按批次区分。</footer>
</main>
<script>
const {rows,notes}=__DATA__;
const $=s=>document.querySelector(s)
function add(parent,tag,text,cls=''){const e=document.createElement(tag);e.className=cls;e.textContent=text;parent.append(e);return e}
const batches=['全部','早期670','第九轮200','独立70','追加30']
let active=0, page=0, filtered=[], size=30
batches.forEach((name,index)=>{
  let x=rows.filter(r=>!index||r.批次===name),pass=x.filter(r=>r.严格判分==='通过').length
  let b=add($('nav'),'button',(['统一复测','前八轮','第九轮','新题复测','追加首测'])[index])
  add(add(b,'strong',pass+' / '+x.length),'em',(100*pass/x.length).toFixed(1)+'%')
  add(add(b,'span',''),'i','').style.width=(100*pass/x.length)+'%'
  b.onclick=()=>{active=index;apply()}
})
function detail(r,b){
  document.querySelectorAll('#matches .active').forEach(x=>x.classList.remove('active'))
  b.classList.add('active')
  let a=$('article');a.replaceChildren()
  add(a,'b',r.批次+'　'+r.编号+'　'+r.严格判分+'　'+r.变化,r.严格判分==='通过'?'good':'bad')
  add(a,'h2',r.提问)
  const list=pairs=>{
    let dl=add(a,'dl','')
    pairs.forEach(([label,value])=>{if(value){add(dl,'dt',label);add(dl,'dd',value)}})
  }
  list([['预标段号',r.预标段号],['限定资料',r.限定或拒答资料],['判分条件',r.事实正则或精确摘录],['本轮理解',r.本轮理解],['首个缺口',r.首个缺口]])
  let note=notes[r.批次+'/'+r.编号]
  if(note)add(a,'p','复核意见　'+note,'notes')
  add(a,'h3','本轮输出　'+r.状态+'　'+r.耗时毫秒+' ms')
  add(a,'p',r.答复或建议||r.提示||'无答复或建议','quote')
  add(a,'h3','原文定位')
  list([['检索前列',r.检索前列],['模型上下文',r.模型上下文],['最终引用',r.引用||'无'],['候选段落',r.候选]])
  if(r.上轮结果){
    add(a,'h3',(r.批次==='独立70'?'首测输出　':'上轮输出　')+r.上轮结果+'　'+r.上轮毫秒+' ms')
    add(a,'p',r.上轮答复||'无答复或建议','quote')
    list([['上轮引用',r.上轮引用||'无']])
  }
  a.scrollTop=0
}
function render(){
  let box=$('#matches');box.replaceChildren()
  const n=filtered.length, start=page*size
  $('#count').textContent=n?'共 '+n+' 项　显示 '+(start+1)+' – '+Math.min(start+size,n):'未找到匹配问题'
  $('#prev').disabled=!page;$('#next').disabled=start+size>=n
  filtered.slice(start,start+size).forEach((r,i)=>{
    let b=add(box,'button','')
    add(b,'b',r.编号)
    add(b,'small',r.严格判分+'　'+r.耗时毫秒+' ms',r.严格判分==='通过'?'good':'bad')
    add(b,'p',r.提问)
    b.onclick=()=>detail(r,b)
    if(!i)detail(r,b)
  })
  if(!n)$('article').textContent='请更换关键词或重置筛选。'
  box.scrollTop=0
}
function apply(){
  page=0
  document.querySelectorAll('nav button').forEach((b,i)=>b.setAttribute('aria-pressed',String(active===i)))
  const f=$('#filter').value, q=$('#query').value.trim().toLowerCase()
  filtered=rows.filter(r=>(!active||r.批次===batches[active])&&(!q||Object.values(r).join(' ').toLowerCase().includes(q))&&
    (f==='全部结果'||f==='未通过'&&r.严格判分!=='通过'||r.严格判分===f||r.变化===f||f==='未正确拒答'&&/应拒答|应澄清或拒答/.test(r.严格判分)||f==='跨源引用'&&r.严格判分.includes(f)))
  if($('#sort').selectedIndex) filtered.sort((a,b)=>Number(b.耗时毫秒)-Number(a.耗时毫秒))
  render()
}
$('#query').oninput=$('#sort').onchange=$('#filter').onchange=apply
$('#prev').onclick=()=>{page--;render()};$('#next').onclick=()=>{page++;render()}
$('#reset').onclick=()=>{active=0;$('#query').value='';$('#filter').selectedIndex=$('#sort').selectedIndex=0;apply()}
apply()
</script></html>"""
with (base/'970项逐题对照.csv').open(encoding='utf-8-sig') as f:
    rows=list(csv.DictReader(f))
assert len(rows)==970
data=json.dumps(dict(rows=rows,notes=read(base/'review.json')),ensure_ascii=False).replace('<',r'\u003c')
(base/'逐题复核.html').write_text(template.replace('__DATA__',data),encoding='utf8')

