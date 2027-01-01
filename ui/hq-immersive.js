/* ZiMiL HQ: isolated Three.js scene. Existing owner APIs and controls remain untouched. */
(function(){
"use strict";
var root=document.getElementById("hq-immersive");if(!root)return;
var stage=root.querySelector(".hq3d-stage"),canvas=root.querySelector(".hq3d-canvas"),fallback=root.querySelector(".hq3d-fallback"),loading=root.querySelector(".hq3d-loading"),detail=root.querySelector(".hq3d-detail");
var THREE=null,renderer=null,scene=null,camera=null,raf=0,disposed=false,zoom=15,azimuth=.72,elevation=.78,drag=null,agents=[],deskCount=0,raycaster,mouse,selected=null;
var lowPower=window.innerWidth<700||(navigator.deviceMemory&&navigator.deviceMemory<=4);
var resizeObserver=null,staffObserver=null,visibilityHandler=null,pagehideHandler=null,wheelHandler=null,pointerCancelHandler=null,zoomInButton=null,zoomOutButton=null,resetButton=null;
var reduced=window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;
function staffData(){return Array.prototype.slice.call(document.querySelectorAll("#staff .emp")).map(function(n){return{name:(n.querySelector("b")||n).textContent.trim(),meta:(n.querySelector(".mut")||{}).textContent||""};}).filter(function(x){return x.name;}).slice(0,18);}
function showDetail(p){selected=p;detail.hidden=false;detail.textContent="";var b=document.createElement("strong"),s=document.createElement("span");b.textContent=p.name;s.textContent=p.meta||"لا توجد تفاصيل إضافية متاحة في بطاقة الموظف الحالية.";detail.appendChild(b);detail.appendChild(s);}
function fallbackMode(message){loading.textContent=message||"تعذّر تشغيل العرض ثلاثي الأبعاد على هذا الجهاز. يمكنك استخدام لوحة المقر والموظفين أدناه.";loading.classList.add("is-error");loading.hidden=true;fallback.hidden=false;canvas.hidden=true;}
function mat(color,rough,metal,emissive){return new THREE.MeshStandardMaterial({color:color,roughness:rough==null?.62:rough,metalness:metal||0,emissive:emissive||0,emissiveIntensity:emissive?.28:0});}
function box(parent,w,h,d,material,x,y,z){var m=new THREE.Mesh(new THREE.BoxGeometry(w,h,d),material);m.position.set(x,y,z);m.castShadow=true;m.receiveShadow=true;parent.add(m);return m;}
function sphere(parent,r,material,x,y,z){var m=new THREE.Mesh(new THREE.SphereGeometry(r,18,14),material);m.position.set(x,y,z);m.castShadow=true;parent.add(m);return m;}
function cylinder(parent,rt,rb,h,material,x,y,z){var m=new THREE.Mesh(new THREE.CylinderGeometry(rt,rb,h,20),material);m.position.set(x,y,z);m.castShadow=true;parent.add(m);return m;}
function makeLabel(text,x,z,color){var c=document.createElement("canvas"),ctx=c.getContext("2d");c.width=512;c.height=128;ctx.clearRect(0,0,512,128);ctx.fillStyle="#071626";ctx.strokeStyle="#4cc9e8";ctx.lineWidth=4;ctx.roundRect(8,8,496,112,22);ctx.fill();ctx.stroke();ctx.font="700 38px system-ui";ctx.textAlign="center";ctx.fillStyle=color||"#a9efff";ctx.fillText(text,256,80);var tex=new THREE.CanvasTexture(c);var mesh=new THREE.Mesh(new THREE.PlaneGeometry(4.8,1.2),new THREE.MeshBasicMaterial({map:tex,transparent:true,side:THREE.DoubleSide}));mesh.position.set(x,3.1,z);scene.add(mesh);}
function buildRoom(x,z,w,d,name,tint){
var floor=box(scene,w,.22,d,mat(0x10263a,.48,.35),x,0,z);floor.receiveShadow=true;
var wallmat=mat(0x18334a,.5,.24),glass=new THREE.MeshPhysicalMaterial({color:tint,roughness:.22,metalness:.25,transparent:true,opacity:.24});
box(scene,w,.12,.16,mat(tint,.28,.5,tint),x,.18,z-d/2);
box(scene,.14,2.2,d,wallmat,x-w/2,1.15,z);
box(scene,.14,2.2,d,wallmat,x+w/2,1.15,z);
box(scene,w,2.2,.14,wallmat,x,1.15,z-d/2);
var strip=box(scene,w*.72,.035,.04,mat(tint,.3,.3,tint),x,2.3,z-d/2+.25);strip.castShadow=false;
var pane=box(scene,w*.42,1.25,.04,glass,x,1.05,z-d/2+.1);pane.castShadow=false;
makeLabel(name,x,z,tint===0x9c78ff?"#d5c4ff":"#b7f4ff");
}
function makeDesk(x,z,index){
var wood=mat(0x254761,.38,.35),screen=mat(0x071c30,.22,.45,0x087aa0),leg=mat(0x52758b,.35,.6);
box(scene,1.55,.13,.82,wood,x,.92,z);[-.58,.58].forEach(function(dx){[-.27,.27].forEach(function(dz){box(scene,.07,.88,.07,leg,x+dx,.45,z+dz);});});
box(scene,.85,.56,.055,screen,x,.1+1.35,z-.26);box(scene,.9,.035,.08,mat(0x2ac8ed,.3,.2,0x087d9d),x,1.35,z-.22);
cylinder(scene,.32,.34,.09,mat(0x1b3448),x,1.02,z+.68);
}
function makePerson(person,index,x,z){
 var g=new THREE.Group();g.position.set(x,0,z);scene.add(g);
 var skin=mat([0xd7a17f,0xb97b5d,0xe2b99a,0x98644e,0xc98d70,0xe8c1a2][index%6],.78,0),hair=mat([0x172333,0x30251f,0x1c1d28,0x4b3026,0x222a36][index%5],.72,0),shirt=mat([0x22a6c5,0x566de0,0x8a64d6,0x1b927e,0xc47a42,0x3978a8][index%6],.48,.12),pants=mat([0x20334c,0x27334b,0x25283c,0x263b3c][index%4],.7,.06),trim=mat([0x9cf4ff,0xf0c879,0xd6c8ff,0x83e6c1][index%4],.32,.35),dark=mat(0x111d2c,.68,0),white=mat(0xf1f6fa,.3,0),iris=mat([0x315f78,0x493a2b,0x315b4c,0x4c416f][index%4],.32,0);
 var torso=new THREE.Group();torso.position.y=1.27;g.add(torso);
 var body=new THREE.Mesh(new THREE.CapsuleGeometry(.285,.48,6,14),shirt);body.castShadow=true;torso.add(body);
 if(index%3!==1){var jacket=box(torso,.48,.52,.13,mat([0x173b55,0x293858,0x3a2b52,0x17473f][index%4],.55,.12),0,.02,.19);jacket.castShadow=true;var lapelL=new THREE.Mesh(new THREE.ConeGeometry(.12,.35,3),trim);lapelL.position.set(-.105,.22,.285);lapelL.rotation.z=-.28;lapelL.rotation.x=.28;torso.add(lapelL);var lapelR=lapelL.clone();lapelR.position.x=.105;lapelR.rotation.z=.28;torso.add(lapelR);}else{cylinder(torso,.12,.17,.12,trim,0,.3,.02);box(torso,.055,.28,.025,trim,0,.08,.29);}
 cylinder(torso,.075,.085,.15,skin,0,.38,0);
 var head=new THREE.Group();head.position.set(0,.62,.015);torso.add(head);
 sphere(head,.205,skin,0,0,0).scale.set(.9,1.12,.88);sphere(head,.07,skin,-.205,-.025,0);sphere(head,.07,skin,.205,-.025,0);sphere(head,.211,hair,0,.125,-.035).scale.set(1.02,.58,.94);
 if(index%4===0)sphere(head,.16,hair,-.12,.055,.105).scale.set(.7,.42,.7);else if(index%4===1)sphere(head,.12,hair,.12,.12,.04).scale.set(1.15,.42,.9);else if(index%4===2){sphere(head,.08,hair,-.17,.02,.015);sphere(head,.08,hair,.17,.02,.015);}else sphere(head,.17,hair,0,.16,-.015).scale.set(1.05,.34,.95);
 [-.075,.075].forEach(function(ex){sphere(head,.037,white,ex,.015,.176);sphere(head,.018,iris,ex,.012,.207);sphere(head,.008,dark,ex,.012,.222);box(head,.072,.018,.025,hair,ex,.07,.17);});
 sphere(head,.027,skin,0,-.045,.19);box(head,.075,.012,.014,mat(0x784b4b),0,-.105,.174);
 if(index%4===0){[-.075,.075].forEach(function(ex){var frame=new THREE.Mesh(new THREE.TorusGeometry(.052,.008,6,16),trim);frame.position.set(ex,.015,.205);head.add(frame);});box(head,.14,.012,.012,trim,0,.015,.2);}else if(index%4===1){var band=new THREE.Mesh(new THREE.TorusGeometry(.225,.018,7,28,Math.PI),trim);band.position.set(0,.02,-.015);band.rotation.x=.1;head.add(band);sphere(head,.045,trim,-.22,-.035,0);}
 function arm(px){var pivot=new THREE.Group();pivot.position.set(px,.36,.015);torso.add(pivot);cylinder(pivot,.105,.085,.28,shirt,0,-.14,0);var fore=new THREE.Group();fore.position.y=-.27;pivot.add(fore);cylinder(fore,.075,.065,.25,skin,0,-.12,.01);sphere(fore,.075,skin,0,-.27,.015);return{upper:pivot,lower:fore};}
 var armL=arm(-.32),armR=arm(.32);
 function leg(px){var hip=new THREE.Group();hip.position.set(px,-.02,0);g.add(hip);cylinder(hip,.12,.105,.38,pants,0,-.19,0);var knee=new THREE.Group();knee.position.y=-.38;hip.add(knee);cylinder(knee,.095,.105,.36,pants,0,-.18,0);box(knee,.19,.095,.34,dark,0,-.39,.075);return{hip:hip,knee:knee};}
 var legL=leg(-.14),legR=leg(.14);
 if(index%4===2){box(torso,.19,.27,.035,mat(0x152a40),.36,.03,.08);box(torso,.16,.23,.012,mat(0x49c9e8,.3,.1,0x087caa),.36,.03,.105);}else if(index%4===3){box(torso,.105,.12,.025,trim,.16,.31,.245);}
 g.userData={person:person,arms:[armL.upper,armR.upper],forearms:[armL.lower,armR.lower],legs:[legL.hip,legR.hip],knees:[legL.knee,legR.knee],phase:index*.83,style:index%4};
 var hit=sphere(g,.36,mat(0xffffff,.9),0,1.25,0);hit.material.transparent=true;hit.material.opacity=0;hit.userData.agent=g;agents.push(g);return g;
}
function populatePeople(){
agents.forEach(function(g){scene.remove(g);g.traverse(function(o){if(o.geometry)o.geometry.dispose();if(o.material){if(Array.isArray(o.material))o.material.forEach(function(m){m.dispose();});else o.material.dispose();}});});agents=[];
var people=staffData();if(!people.length)people=[{name:"فريق زميل",meta:"بانتظار بيانات الموظفين"}];
people.forEach(function(p,i){var coords=[[-6.4,-3.5],[3.2,-3.5],[-6.2,3.4],[3.4,3.5]][i%4],row=Math.floor(i/4),x=coords[0]+(i%2)*1.5,z=coords[1]+row*.85;if(i>=deskCount)makeDesk(x,z,i);makePerson(p,i,x,z+.72);});
deskCount=Math.max(deskCount,people.length);
if(reduced&&renderer&&camera)renderer.render(scene,camera);
}
function addLights(){scene.add(new THREE.HemisphereLight(0xb9e8ff,0x0a1325,2.1));var key=new THREE.DirectionalLight(0xc5eaff,3.2);key.position.set(-7,12,8);key.castShadow=true;key.shadow.mapSize.set(lowPower?512:1024,lowPower?512:1024);scene.add(key);var rim=new THREE.PointLight(0x27c9f0,42,24);rim.position.set(0,5,-4);scene.add(rim);var violet=new THREE.PointLight(0x966bff,32,18);violet.position.set(7,4,5);scene.add(violet);}
function build(){
scene=new THREE.Scene();scene.background=new THREE.Color(0x07111f);scene.fog=new THREE.Fog(0x07111f,20,42);
camera=new THREE.PerspectiveCamera(42,1,.1,100);raycaster=new THREE.Raycaster();mouse=new THREE.Vector2();
renderer=new THREE.WebGLRenderer({canvas:canvas,antialias:!lowPower&&window.devicePixelRatio<2,alpha:false,powerPreference:"low-power"});renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,lowPower?1:1.5));renderer.shadowMap.enabled=!lowPower;renderer.shadowMap.type=THREE.PCFSoftShadowMap;renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.12;
var ground=box(scene,22,.25,16,mat(0x0b1c2d,.7,.22),0,-.2,0);ground.receiveShadow=true;
var grid=new THREE.GridHelper(22,22,0x24506b,0x17334a);grid.position.y=-.06;scene.add(grid);
buildRoom(-5,-3,7,5,"OPERATIONS",0x35c7e9);buildRoom(4.5,-3,7,5,"RESEARCH LAB",0x9c78ff);buildRoom(-5,4,7,5,"CREATIVE STUDIO",0xe2a45b);buildRoom(4.5,4,7,5,"LEARNING",0x42d6a4);
addLights();
var central= new THREE.Mesh(new THREE.CylinderGeometry(1.2,1.5,.35,48),mat(0x1a4763,.28,.5,0x0a8ab0));central.position.set(0,.2,0);central.castShadow=true;scene.add(central);
var orb=new THREE.Mesh(new THREE.IcosahedronGeometry(.8,2),new THREE.MeshPhysicalMaterial({color:0x39c9ec,metalness:.35,roughness:.18,transmission:.15,emissive:0x075b7d,emissiveIntensity:.6}));orb.position.set(0,2.25,0);scene.add(orb);
var ring=new THREE.Mesh(new THREE.TorusGeometry(1.25,.025,8,90),mat(0x66e5ff,.22,.55,0x18a7d1));ring.position.copy(orb.position);ring.rotation.x=Math.PI/2.7;scene.add(ring);
populatePeople();
var rail=mat(0x21445b,.38,.55);for(var i=0;i<4;i++){var x=-8.7+i*5.8;box(scene,.06,.9,.06,rail,x,.42,-7.55);box(scene,5.5,.05,.06,rail,x+2.7,.82,-7.55);}
updateCamera();resize();renderer.render(scene,camera);fallback.hidden=true;canvas.hidden=false;loading.hidden=true;
}
function updateCamera(){if(!camera)return;var target=new THREE.Vector3(0,1,0);camera.position.set(target.x+zoom*Math.sin(azimuth)*Math.cos(elevation),target.y+zoom*Math.sin(elevation),target.z+zoom*Math.cos(azimuth)*Math.cos(elevation));camera.lookAt(target);if(reduced&&renderer)renderer.render(scene,camera);}
function resize(){if(!renderer||!stage)return;var w=Math.max(1,stage.clientWidth),h=Math.max(1,stage.clientHeight);renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();if(reduced)renderer.render(scene,camera);}
function tick(t){if(disposed||!renderer)return;if(document.hidden){raf=0;return;}if(reduced){renderer.render(scene,camera);raf=0;return;}raf=requestAnimationFrame(t);agents.forEach(function(g){var p=g.userData.phase+t*.001,style=g.userData.style;g.userData.arms[0].rotation.x=Math.sin(p*(style===1?1.1:1.45))*(style===2?.12:.25)-.18;g.userData.arms[1].rotation.x=Math.cos(p*(style===3?1.1:1.35))*(style===2?.1:.23)-.2;g.userData.arms[0].rotation.z=-.08+Math.sin(p*.7)*.045;g.userData.arms[1].rotation.z=.08+Math.cos(p*.8)*.045;g.userData.forearms[0].rotation.x=-.25+Math.sin(p*1.8)*.18;g.userData.forearms[1].rotation.x=-.25+Math.cos(p*1.7)*.18;g.userData.legs[0].rotation.x=Math.sin(p*.75)*.025;g.userData.legs[1].rotation.x=-Math.sin(p*.75)*.025;g.userData.knees[0].rotation.x=Math.max(0,Math.sin(p*.75))*.035;g.userData.knees[1].rotation.x=Math.max(0,-Math.sin(p*.75))*.035;});scene.children.forEach(function(o){if(o.geometry&&o.geometry.type==="IcosahedronGeometry")o.rotation.y=t*.00018;});renderer.render(scene,camera);}
function pick(ev){var r=canvas.getBoundingClientRect();mouse.x=((ev.clientX-r.left)/r.width)*2-1;mouse.y=-((ev.clientY-r.top)/r.height)*2+1;raycaster.setFromCamera(mouse,camera);var hits=raycaster.intersectObjects(agents,true);for(var i=0;i<hits.length;i++){var a=hits[i].object;while(a&&!a.userData.agent)a=a.parent;if(a&&a.userData.agent){showDetail(a.userData.agent.userData.person);return;}}}
function down(e){drag={x:e.clientX,y:e.clientY,az:azimuth,el:elevation};canvas.setPointerCapture(e.pointerId);}
function move(e){if(!drag)return;azimuth=drag.az-(e.clientX-drag.x)*.006;elevation=Math.max(.25,Math.min(1.25,drag.el+(e.clientY-drag.y)*.004));updateCamera();}
function up(e){if(!drag)return;var moved=Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y);drag=null;if(moved<7)pick(e);}
function cancelPointer(){drag=null;}
function onWheel(e){e.preventDefault();zoom=Math.max(9,Math.min(24,zoom+e.deltaY*.012));updateCamera();}
function onZoomIn(){zoom=Math.max(9,zoom-1.4);updateCamera();}
function onZoomOut(){zoom=Math.min(24,zoom+1.4);updateCamera();}
function onReset(){zoom=15;azimuth=.72;elevation=.78;updateCamera();}
canvas.addEventListener("pointerdown",down);canvas.addEventListener("pointermove",move);canvas.addEventListener("pointerup",up);
pointerCancelHandler=cancelPointer;canvas.addEventListener("pointercancel",pointerCancelHandler);
wheelHandler=onWheel;canvas.addEventListener("wheel",wheelHandler,{passive:false});
zoomInButton=root.querySelector("[data-hq3d-zoom-in]");zoomOutButton=root.querySelector("[data-hq3d-zoom-out]");resetButton=root.querySelector("[data-hq3d-reset]");
if(zoomInButton)zoomInButton.addEventListener("click",onZoomIn);
if(zoomOutButton)zoomOutButton.addEventListener("click",onZoomOut);
if(resetButton)resetButton.addEventListener("click",onReset);
if(window.ResizeObserver){resizeObserver=new ResizeObserver(resize);resizeObserver.observe(stage);}else window.addEventListener("resize",resize);
visibilityHandler=function(){if(document.hidden){if(raf)cancelAnimationFrame(raf);raf=0;return;}if(renderer&&!disposed){resize();if(!reduced&&!raf)raf=requestAnimationFrame(tick);}};
document.addEventListener("visibilitychange",visibilityHandler);
function cleanup(){
 if(disposed)return;disposed=true;
 if(raf)cancelAnimationFrame(raf);raf=0;
 if(resizeObserver)resizeObserver.disconnect();
 if(staffObserver)staffObserver.disconnect();
 if(visibilityHandler)document.removeEventListener("visibilitychange",visibilityHandler);
 if(pagehideHandler)window.removeEventListener("pagehide",pagehideHandler);
 canvas.removeEventListener("pointerdown",down);canvas.removeEventListener("pointermove",move);
 canvas.removeEventListener("pointerup",up);
 if(pointerCancelHandler)canvas.removeEventListener("pointercancel",pointerCancelHandler);
 if(wheelHandler)canvas.removeEventListener("wheel",wheelHandler);
 if(zoomInButton)zoomInButton.removeEventListener("click",onZoomIn);
 if(zoomOutButton)zoomOutButton.removeEventListener("click",onZoomOut);
 if(resetButton)resetButton.removeEventListener("click",onReset);
 window.removeEventListener("resize",resize);
 if(scene)scene.traverse(function(o){
  if(o.geometry)o.geometry.dispose();
  if(o.material){var list=Array.isArray(o.material)?o.material:[o.material];list.forEach(function(m){
   Object.keys(m).forEach(function(k){var value=m[k];if(value&&value.isTexture)value.dispose();});
   m.dispose();
  });}
 });
 if(renderer){renderer.dispose();if(renderer.forceContextLoss)renderer.forceContextLoss();renderer=null;}
 scene=null;camera=null;agents=[];selected=null;
}
pagehideHandler=function(ev){if(!ev.persisted)cleanup();};
window.addEventListener("pagehide",pagehideHandler);
import("/three.module.min.js").then(function(mod){if(disposed)return;THREE=mod;build();raf=requestAnimationFrame(tick);}).catch(function(err){cleanup();root.dataset.hq3dFallbackReason=String(err&&err.message||err||"unknown").slice(0,180);fallbackMode("تعذّر تحميل محرك 3D. لوحة المقر وبطاقات الموظفين تظل متاحة بالكامل.");});
var staff=document.getElementById("staff");if(staff&&window.MutationObserver){staffObserver=new MutationObserver(function(){if(!scene)return;populatePeople();});staffObserver.observe(staff,{childList:true,subtree:true});}
})();