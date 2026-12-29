#!/usr/bin/env python3
"""ZiMiL Nova: design-only layer (Record 38, applied from the owner's
provided design script).  python scripts/zimil_nova.py  |  --undo

Appends a marked block to ui/app.css and ui/zimil-avatar.js:
- a fresh global design system (theme vars, glass header, unified sizes,
  card/composer surfaces, focus rings) inspired by modern chat UIs but
  original to ZiMiL;
- free-flowing chat prose (no boxes around replies/steps — code stays in
  its copyable block), owner strict rule: no text outside its card;
- a new full-body animated companion character (hair/brows/ears/nose/
  mouth/arms/legs) that lives INSIDE the existing stage (journey strip,
  proposal card, rename and themes keep working), reacts to chat states,
  follows the pointer with its eyes, reacts when its parts are tapped,
  and moves its mouth with speech (word-boundary visemes for the device
  voice + loudness-driven mouth for played audio);
- the ✦ side hub panel (desktop) / bottom sheet (mobile) mirroring the
  real buttons, with two live sliders: button size and character size.

Honest limits: lip movement is best-effort (true per-phoneme timing needs
a TTS engine that emits timings); the design is a layer over the current
UI so nothing existing breaks. Undo removes both marked blocks cleanly.
"""

import re
import sys

from pathlib import Path

A, B = "/* NOVA-START */", "/* NOVA-END */"

CSS = r"""
/* ===== ZiMiL Nova design layer (Record 38) ===== */
body.z-dark{--n-bg:#070d1a;--n-card:#0f1a2e;--n-line:#22365a;--n-ink:#eaf4ff;--n-glow:#38bdf8}
body,body.z-light{--n-bg:#f3f8fd;--n-card:#fff;--n-line:#d5e5f5;--n-ink:#0d1b2e;--n-glow:#0284c7}
body{background:radial-gradient(900px 420px at 50% -10%,color-mix(in srgb,var(--n-glow) 18%,transparent),transparent),var(--n-bg)!important;color:var(--n-ink)}
#app{background:transparent!important}
.arena-header{background:color-mix(in srgb,var(--n-card) 82%,transparent)!important;backdrop-filter:blur(14px);border-bottom:1px solid var(--n-line)!important}
#app button,.drawer button,.modal button{border-radius:12px;transition:transform .15s,box-shadow .15s}
#app button:hover,.drawer button:hover,.modal button:hover{box-shadow:0 0 0 1px var(--n-glow),0 6px 18px -8px var(--n-glow)}
#app button:active{transform:scale(.95)}
:focus-visible{outline:2px solid var(--n-glow)!important;outline-offset:2px}
.composer,#composer{background:var(--n-card)!important;border:1px solid var(--n-line)!important;border-radius:24px!important;box-shadow:0 18px 40px -22px var(--n-glow);width:min(100% - 16px,820px);margin-inline:auto}
#prompt{background:transparent!important;color:var(--n-ink)!important;unicode-bidi:plaintext}
#chat-box{width:min(100%,860px);margin-inline:auto}
#chat-box p,#chat-box li{unicode-bidi:plaintext;line-height:1.85}
#chat-box pre{direction:ltr;text-align:left;border-radius:14px;border:1px solid var(--n-line)}
.drawer,.modal>*,#composer-action-sheet{border-color:var(--n-line)!important;border-radius:22px}
input,select,textarea{border-radius:12px}
#zimil-toast,#zimil-offline-banner,#zimil-digest-banner{border:1px solid var(--n-glow)!important;border-radius:16px!important;box-shadow:0 12px 30px -14px var(--n-glow)}
/* sizes (owner-controllable from the ✦ panel) */
body{--nv-btn:44px;--nv-char:170px}
#app button{min-height:calc(var(--nv-btn) - 4px);min-width:calc(var(--nv-btn) - 4px)}
.drawer button,.modal button,#nv-hub button{min-height:var(--nv-btn)}
.modal>*:first-child{max-width:min(560px,calc(100vw - 24px));max-height:88dvh;overflow:auto;box-sizing:border-box}
.drawer{max-width:min(380px,90vw);box-sizing:border-box}
#zimil-toast,#zimil-offline-banner,#zimil-digest-banner{max-width:min(520px,calc(100vw - 24px));box-sizing:border-box}
#app input,#app select,.modal input,.modal select,.modal textarea{min-height:var(--nv-btn);max-width:100%;box-sizing:border-box;font-size:16px}
/* character: in the page flow inside the stage, never over the chat */
#nv-hero{flex:0 0 auto;display:flex;justify-content:center;padding:6px;transition:.4s}
#nv-hero svg{width:auto;height:var(--nv-char);overflow:visible;cursor:pointer;touch-action:manipulation}
#nv-hero.small svg{height:calc(var(--nv-char)*.52)}
@media(max-height:560px){#nv-hero svg,#nv-hero.small svg{height:64px}}
#zimil-stage.nv-on .zhc-char{display:none}
#nv-hero g,#nv-hero .p{transform-box:fill-box;transform-origin:center;transition:transform .25s}
#nv-hero .all{animation:nvf 4s ease-in-out infinite}
#nv-hero .aL,#nv-hero .aR,#nv-hero .lL,#nv-hero .lR{transform-origin:50% 0}
#nv-hero .eye{animation:nvb 4.5s infinite}
@keyframes nvf{50%{transform:translateY(-5px)}}
@keyframes nvt{50%{transform:scale(1.15)}}
@keyframes nvb{0%,94%,100%{transform:scaleY(1)}97%{transform:scaleY(.08)}}
[data-s=listen] .head{transform:rotate(-7deg)}[data-s=listen] .ear{animation:nvt .8s infinite}
[data-s=think] .aR,[data-r=nose] .aR{transform:rotate(-140deg)}[data-s=think] .brR{transform:translateY(-6px)}
[data-s=write] .aL{animation:nvk .3s infinite}[data-s=write] .aR{animation:nvk .3s .15s infinite}
[data-s=talk] .aR{animation:nvw 1.4s ease-in-out infinite}[data-s=talk] .head{animation:nvn 1.8s infinite}
[data-s=happy] .aL{transform:rotate(130deg)}[data-s=happy] .aR{transform:rotate(-130deg)}[data-s=happy] .lR{transform:rotate(-20deg)}
[data-s=sad] .head{transform:translateY(4px) rotate(5deg)}[data-s=sad] .brL{transform:rotate(-16deg)}[data-s=sad] .brR{transform:rotate(16deg)}
[data-s=ask] .brL{transform:translateY(-7px)}[data-s=ask] .head{transform:rotate(9deg)}
[data-r=hair] .hair{animation:nvt .25s 3}[data-r=ear] .head{transform:rotate(12deg)}[data-r=eye] .eye{transform:scaleY(.1)}
[data-r=body] .all{animation:nvf .3s 2}[data-r=arm] .aL{animation:nvw .5s 2}[data-r=leg] .lL{transform:rotate(35deg)}
@keyframes nvk{50%{transform:rotate(-24deg)}}
@keyframes nvw{50%{transform:rotate(-45deg)}}
@keyframes nvn{50%{transform:rotate(3deg)}}
@media(prefers-reduced-motion:reduce){#nv-hero *{animation:none!important}}
/* ✦ hub panel */
#nv-fab{flex:0 0 auto;width:var(--nv-btn);height:var(--nv-btn);border:0;border-radius:14px;background:var(--n-glow);color:#fff;font-size:20px;cursor:pointer}
#nv-hub{position:fixed;z-index:41;inset:auto 8px 8px 8px;max-height:75vh;overflow:auto;padding:14px;background:var(--n-card);color:var(--n-ink);border:1px solid var(--n-line);border-radius:24px;box-shadow:0 20px 60px -20px #000;direction:rtl}
#nv-hub[hidden]{display:none}
#nv-hub h4{margin:12px 4px 6px;font-size:13px;color:var(--n-glow)}
#nv-hub div{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:8px}
#nv-hub button{font:inherit;font-size:13px;padding:12px 6px;background:transparent;color:inherit;border:1px solid var(--n-line);border-radius:14px;cursor:pointer}
#nv-hub label{display:block;font-size:12px;margin:8px 4px}#nv-hub input{width:100%}
@media(min-width:1100px){#nv-hub,#nv-hub[hidden]{display:block;inset:64px 10px 10px auto;width:240px;max-height:none}#app{padding-right:256px;box-sizing:border-box}#nv-fab{display:none}}
/* Record 38 free chat (owner strict rule 23): replies, steps and model
   switches flow freely on the screen — no boxes/borders around prose.
   Code blocks keep their surface (copyable, LTR) by design. */
#chat-box .msg-row{background:transparent!important;border:0!important;box-shadow:none!important}
#chat-box .msg-bubble{background:transparent!important;border:0!important;box-shadow:none!important;border-radius:0!important;padding:2px 0;max-width:100%}
#chat-box .msg-meta{background:transparent!important;border:0!important;box-shadow:none!important}
#chat-box .zimil-checkin,#chat-box .zimil-correction-bar{background:transparent!important;border:0!important;box-shadow:none!important}
/* Record 38: correction verdict bar + branch/drive banners */
.zimil-correction-bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:4px;font-size:.78rem;color:#fcd34d}
.zimil-correction-bar button{border-radius:999px;padding:3px 12px;cursor:pointer;font-weight:700}
.zcb-ok{background:rgba(52,211,153,.18);border:1px solid rgba(52,211,153,.6);color:#6ee7b7}
.zcb-no{background:rgba(148,163,184,.12);border:1px solid rgba(148,163,184,.5);color:#cbd5e1}
"""

JS = r"""
/* ===== ZiMiL Nova character + hub (Record 38; lives inside the existing
   stage when present so journey/proposal/rename/themes keep working) ===== */
;(()=>{const init=()=>{const $=i=>document.getElementById(i),chat=$('chat-box');if(!chat||$('nv-hero'))return;
const hero=document.createElement('div');hero.id='nv-hero';hero.dataset.s='idle';hero.setAttribute('aria-hidden','true');
hero.innerHTML='<svg viewBox="0 0 200 270"><g class="all"><g class="lL" data-p="leg"><path d="M82 190v54" stroke="#1e3a8a" stroke-width="18" stroke-linecap="round"/><ellipse cx="78" cy="254" rx="18" ry="10" fill="#f59e0b"/></g><g class="lR" data-p="leg"><path d="M118 190v54" stroke="#1e3a8a" stroke-width="18" stroke-linecap="round"/><ellipse cx="122" cy="254" rx="18" ry="10" fill="#f59e0b"/></g><path data-p="body" d="M66 138q34-16 68 0l6 56q-40 18-80 0Z" fill="#0ea5e9"/><path d="M88 134l12 20 12-20" fill="#e0f2fe"/><g class="aL" data-p="arm"><path d="M70 142L46 188" stroke="#0284c7" stroke-width="15" stroke-linecap="round"/><circle cx="44" cy="193" r="10" fill="#e9b48c"/></g><g class="aR" data-p="arm"><path d="M130 142l24 46" stroke="#0284c7" stroke-width="15" stroke-linecap="round"/><circle cx="156" cy="193" r="10" fill="#e9b48c"/></g><g class="head"><circle class="p ear" data-p="ear" cx="48" cy="84" r="13" fill="#e9b48c"/><circle class="p ear" data-p="ear" cx="152" cy="84" r="13" fill="#e9b48c"/><ellipse cx="100" cy="80" rx="52" ry="56" fill="#f2c29b"/><path class="p hair" data-p="hair" d="M46 76C36 30 78 8 112 20q14-18 34-10-14 6-11 18 30 18 19 54-8-30-28-38-30 20-70 12-8 8-10 20Z" fill="#14213d"/><path class="p brL" d="M66 63q11-7 23-1" stroke="#14213d" stroke-width="5" fill="none" stroke-linecap="round"/><path class="p brR" d="M111 62q12-6 23 1" stroke="#14213d" stroke-width="5" fill="none" stroke-linecap="round"/><g class="eye" data-p="eye"><ellipse cx="78" cy="80" rx="12" ry="11" fill="#fff"/><g class="pu"><circle cx="78" cy="80" r="6.5" fill="#0369a1"/><circle cx="80" cy="77" r="2" fill="#fff"/></g></g><g class="eye" data-p="eye"><ellipse cx="122" cy="80" rx="12" ry="11" fill="#fff"/><g class="pu"><circle cx="122" cy="80" r="6.5" fill="#0369a1"/><circle cx="124" cy="77" r="2" fill="#fff"/></g></g><path class="p" data-p="nose" d="M100 88q-9 15 3 15" stroke="#c98d66" stroke-width="3.5" fill="none" stroke-linecap="round"/><ellipse id="nv-m" data-p="mouth" cx="100" cy="116" rx="13" ry="2.5" fill="#7f1d2d"/></g></g></svg>';
const stage=$('zimil-stage');
if(stage){const wrap=stage.querySelector('.za-body-wrap');const side=stage.querySelector('.za-side-info');
  if(wrap&&side){wrap.insertBefore(hero,side);stage.classList.add('nv-on');}
  else chat.parentNode.insertBefore(hero,chat);}
else chat.parentNode.insertBefore(hero,chat);
const G={'المحادثة':{'btn-new-chat':'محادثة جديدة','btn-chats':'السجل','btn-copy-all':'نسخ الكل'},
'الإبداع':{'btn-img-gen-open':'توليد صورة','btn-media-open':'الوسائط'},
'الصوت والرؤية':{'btn-live-voice-open':'صوت مباشر','btn-wake-word':'كلمة الإيقاظ','btn-tts':'القراءة','btn-vision-quick':'الكاميرا'},
'العقل والأدوات':{'btn-zimil-hub':'المركز','btn-tools':'الأدوات','btn-memory':'الذاكرة','btn-git':'البرمجة'},
'النظام':{'btn-owner-bell':'الإشعارات','btn-usage':'الاستهلاك','btn-settings':'الإعدادات','btn-account':'الحساب','btn-theme-toggle':'فاتح/غامق'}};
const hub=document.createElement('nav'),fab=document.createElement('button');hub.id='nv-hub';hub.hidden=true;hub.setAttribute('aria-label','لوحة زميل');
fab.id='nv-fab';fab.type='button';fab.textContent='✦';fab.setAttribute('aria-label','لوحة زميل');
const draw=()=>{hub.textContent='';for(const[t,items]of Object.entries(G)){const h=document.createElement('h4'),d=document.createElement('div');h.textContent=t;
for(const[id,name]of Object.entries(items)){const src=$(id);if(!src||src.hidden||src.disabled||src.style.display==='none')continue;
const b=document.createElement('button');b.type='button';b.textContent=name;b.onclick=e=>{e.stopPropagation();hub.hidden=true;src.click()};d.appendChild(b)}
if(d.children.length)hub.append(h,d)}
for(const[k,l,a,b,v]of[['--nv-btn','حجم الأزرار',40,56,44],['--nv-char','حجم الشخصية',90,240,170]]){const w=document.createElement('label'),r=document.createElement('input');w.textContent=l;r.type='range';r.min=a;r.max=b;r.value=localStorage.getItem('nv'+k)||v;r.oninput=()=>{document.body.style.setProperty(k,r.value+'px');localStorage.setItem('nv'+k,r.value)};r.oninput();w.appendChild(r);hub.appendChild(w)}};
fab.onclick=e=>{e.stopPropagation();draw();hub.hidden=!hub.hidden};
document.addEventListener('click',e=>{if(!hub.contains(e.target)&&e.target!==fab)hub.hidden=true});
document.addEventListener('keydown',e=>{if(e.key==='Escape')hub.hidden=true});
document.body.append(hub);(document.querySelector('.arena-header')||document.body).append(fab);draw();setTimeout(draw,2500);
const mouth=$('nv-m'),svgEl=hero.querySelector('svg');let talkUntil=0,moodUntil=0,mood='idle',writeUntil=0,an,buf;
const shape=(x,y)=>{if(mouth){mouth.setAttribute('rx',x);mouth.setAttribute('ry',y)}};
const vis=c=>'مبp'.includes(c)?[12,1.5]:'وؤُouw'.includes(c)?[7,9]:'اأآإَa'.includes(c)?[12,11]:'يىِie'.includes(c)?[16,5]:'ف'.includes(c)?[13,3]:[11,6];
const ss=window.speechSynthesis;if(ss&&!ss.__nvPatched){ss.__nvPatched=true;const say=ss.speak.bind(ss);ss.speak=u=>{let t;u.addEventListener('boundary',e=>{clearInterval(t);const w=u.text.slice(e.charIndex).split(/\s/)[0];let i=0;t=setInterval(()=>{if(i>=w.length){clearInterval(t);shape(13,2.5);return}shape(...vis(w[i++].toLowerCase()));talkUntil=Date.now()+300},80/(u.rate||1))});u.addEventListener('start',()=>talkUntil=Date.now()+600);u.addEventListener('end',()=>{clearInterval(t);shape(13,2.5)});say(u)}}
const listen=()=>{const d=()=>{if(!an)return;an.getByteTimeDomainData(buf);let m=0;for(const v of buf)m=Math.max(m,Math.abs(v-128));if(m>4){talkUntil=Date.now()+250;shape(11+m/30,Math.min(13,2+m/7))}else if(Date.now()>talkUntil)shape(13,2.5);requestAnimationFrame(d)};d()};
const tap=(ctx,node)=>{if(!an){an=ctx.createAnalyser();an.fftSize=512;buf=new Uint8Array(512);listen()}if(an.context===ctx&&node.connect)node.connect(an)};
const BS=window.AudioBufferSourceNode;if(BS&&!BS.__nvPatched){BS.__nvPatched=true;const st=BS.prototype.start;BS.prototype.start=function(...a){try{tap(this.context,this)}catch(e){}return st.apply(this,a)}}
const mp=HTMLMediaElement.prototype.play,seen=new WeakSet;let mc;if(!HTMLMediaElement.__nvPatched){HTMLMediaElement.__nvPatched=true;HTMLMediaElement.prototype.play=function(...a){const r=mp.apply(this,a);Promise.resolve(r).then(()=>{if(seen.has(this)||!this.captureStream)return;mc=mc||new AudioContext;tap(mc,mc.createMediaStreamSource(this.captureStream()));seen.add(this)}).catch(()=>{});return r}}
new MutationObserver(()=>{writeUntil=Date.now()+900;const t=(chat.lastElementChild?.textContent||'').slice(-200);mood=/للأسف|آسف|خطأ|فشل/.test(t)?'sad':/[؟?]\s*$/.test(t)?'ask':/تمام|ممتاز|مبروك|نجح|!/.test(t)?'happy':'idle';moodUntil=writeUntil+2500}).observe(chat,{childList:true,subtree:true,characterData:true});
const look=(x,y)=>hero.querySelectorAll('.pu').forEach(p=>p.style.transform=`translate(${x}px,${y}px)`);
addEventListener('pointermove',e=>{const r=svgEl.getBoundingClientRect(),dx=e.clientX-r.x-r.width/2,dy=e.clientY-r.y-r.height/3,d=Math.hypot(dx,dy)||1;look(4*dx/d,3*dy/d)},{passive:true});
svgEl.addEventListener('click',e=>{const p=e.target.closest('[data-p]');if(!p)return;hero.dataset.r=p.dataset.p;setTimeout(()=>delete hero.dataset.r,900)});
const state=()=>{const n=Date.now(),s=$('btn-stop-gen'),p=$('prompt');hero.dataset.s=n<talkUntil?'talk':s&&s.offsetParent?(n<writeUntil?'write':'think'):p&&p.value?'listen':n<moodUntil?mood:'idle';hero.classList.toggle('small',chat.children.length>1)};
setInterval(state,200)};
document.readyState==='loading'?document.addEventListener('DOMContentLoaded',init):init()})();
"""


def main() -> None:
    undo = "--undo" in sys.argv
    files = {Path("ui/app.css"): CSS, Path("ui/zimil-avatar.js"): JS}
    missing = [str(p) for p in files if not p.is_file()]
    if missing:
        sys.exit("Run from the project root. Missing: " + ", ".join(missing))
    for path, code in files.items():
        old = path.read_bytes().decode("utf-8")
        clean = re.sub(r"\n" + re.escape(A) + r".*?" + re.escape(B) + r"\n", "", old, flags=re.S)
        new = clean if undo else f"{clean}\n{A}{code}{B}\n"
        path.write_bytes(new.encode("utf-8"))
        print(("Removed from " if undo else "Installed into ") + str(path))


if __name__ == "__main__":
    main()
