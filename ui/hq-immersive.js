/* ZiMiL HQ: isolated Three.js scene. Existing owner APIs and controls remain untouched. */
(function(){
"use strict";
var root=document.getElementById("hq-immersive");if(!root)return;
var stage=root.querySelector(".hq3d-stage"),canvas=root.querySelector(".hq3d-canvas"),fallback=root.querySelector(".hq3d-fallback"),loading=root.querySelector(".hq3d-loading"),detail=root.querySelector(".hq3d-detail");
var THREE=null,renderer=null,scene=null,camera=null,raf=0,disposed=false,zoom=15,azimuth=.72,elevation=.78,drag=null,agents=[],raycaster,mouse,selected=null,last=0;
var reduced=window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches;
function staffData(){return Array.prototype.slice.call(document.querySelectorAll("#staff .emp")).map(function(n){return{name:(n.querySelector("b")||n).textContent.trim(),meta:(n.querySelector(".mut")||{}).textContent||""};}).filter(function(x){return x.name;}).slice(0,18);}
function showDetail(p){selected=p;detail.textContent="";var b=document.createElement("strong"),s=document.createElement("span");b.textContent=p.name;s.textContent=p.meta||"لا توجد تفاصيل إضافية متاحة في بطاقة الموظف الحالية.";detail.appendChild(b);detail.appendChild(s);}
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
var skin=mat([0xd6a17f,0xb77c5b,0xe0b99a,0x98664f][index%4],.78,0),hair=mat([0x172333,0x30251f,0x1c1d28][index%3]),shirt=mat([0x22a6c5,0x566de0,0x8a64d6,0x1b927e][index%4],.52,.15),pants=mat(0x20334c,.7,0.08);
var torso=new THREE.Group();torso.position.y=1.25;g.add(torso);
var body=new THREE.Mesh(new THREE.CapsuleGeometry(.27,.48,5,10),shirt);body.castShadow=true;torso.add(body);
sphere(torso,.205,skin,0,.56,0);sphere(torso,.212,hair,0,.69,-.025).scale.set(1,.58,1);
var neck=cylinder(torso,.075,.08,.13,skin,0,.32,0);
function limb(px,py,pz,len,material){var pivot=new THREE.Group();pivot.position.set(px,py,pz);torso.add(pivot);var bone=cylinder(pivot,.075,.09,len,material,0,-len/2,0);sphere(pivot,.085,material,0,-len,0);return pivot;}
var armL=limb(-.31,.35,0,.43,skin),armR=limb(.31,.35,0,.43,skin);
var sleeveL=cylinder(armL,.095,.08,.23,shirt,0,-.12,0),sleeveR=cylinder(armR,.095,.08,.23,shirt,0,-.12,0);
var legL=new THREE.Group(),legR=new THREE.Group();legL.position.set(-.13,.84,0);legR.position.set(.13,.84,0);g.add(legL,legR);
cylinder(legL,.11,.12,.62,pants,0,-.31,0);cylinder(legR,.11,.12,.62,pants,0,-.31,0);
sphere(legL,.12,mat(0x101c2c),0,-.62,.08).scale.set(1,.48,1);sphere(legR,.12,mat(0x101c2c),0,-.62,.08).scale.set(1,.48,1);
var badge=box(torso,.12,.1,.025,mat(0x9cf4ff,.25,.2,0x2cc7ed),.12,.45,.235);badge.castShadow=false;
g.userData={person:person,arms:[armL,armR],legs:[legL,legR],phase:index*.8,deskX:x,deskZ:z};
var hit=sphere(g,.34,mat(0xffffff,.9),0,1.25,0);hit.material.transparent=true;hit.material.opacity=0;hit.userData.agent=g;
agents.push(g);return g;
}
function populatePeople(){
agents.forEach(function(g){scene.remove(g);g.traverse(function(o){if(o.geometry)o.geometry.dispose();if(o.material){if(Array.isArray(o.material))o.material.forEach(function(m){m.dispose();});else o.material.dispose();}});});agents=[];
var people=staffData();if(!people.length)people=[{name:"فريق زميل",meta:"بانتظار بيانات الموظفين"}];
people.forEach(function(p,i){var coords=[[-6.4,-3.5],[3.2,-3.5],[-6.2,3.4],[3.4,3.5]][i%4],row=Math.floor(i/4),x=coords[0]+(i%2)*1.5,z=coords[1]+row*.85;if(i>=deskCount)makeDesk(x,z,i);makePerson(p,i,x,z+.72);});
deskCount=Math.max(deskCount,people.length);
}
function addLights(){scene.add(new THREE.HemisphereLight(0xb9e8ff,0x0a1325,2.1));var key=new THREE.DirectionalLight(0xc5eaff,3.2);key.position.set(-7,12,8);key.castShadow=true;key.shadow.mapSize.set(1024,1024);scene.add(key);var rim=new THREE.PointLight(0x27c9f0,42,24);rim.position.set(0,5,-4);scene.add(rim);var violet=new THREE.PointLight(0x966bff,32,18);violet.position.set(7,4,5);scene.add(violet);}
function build(){
scene=new THREE.Scene();scene.background=new THREE.Color(0x07111f);scene.fog=new THREE.Fog(0x07111f,20,42);
camera=new THREE.PerspectiveCamera(42,1,.1,100);raycaster=new THREE.Raycaster();mouse=new THREE.Vector2();
renderer=new THREE.WebGLRenderer({canvas:canvas,antialias:window.devicePixelRatio<2,alpha:false,powerPreference:"low-power"});renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,1.5));renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFSoftShadowMap;renderer.outputColorSpace=THREE.SRGBColorSpace;renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.12;
var ground=box(scene,22,.25,16,mat(0x0b1c2d,.7,.22),0,-.2,0);ground.receiveShadow=true;
var grid=new THREE.GridHelper(22,22,0x24506b,0x17334a);grid.position.y=-.06;scene.add(grid);
buildRoom(-5,-3,7,5,"OPERATIONS",0x35c7e9);buildRoom(4.5,-3,7,5,"RESEARCH LAB",0x9c78ff);buildRoom(-5,4,7,5,"CREATIVE STUDIO",0xe2a45b);buildRoom(4.5,4,7,5,"LEARNING",0x42d6a4);
addLights();
var central= new THREE.Mesh(new THREE.CylinderGeometry(1.2,1.5,.35,48),mat(0x1a4763,.28,.5,0x0a8ab0));central.position.set(0,.2,0);central.castShadow=true;scene.add(central);
var orb=new THREE.Mesh(new THREE.IcosahedronGeometry(.8,2),new THREE.MeshPhysicalMaterial({color:0x39c9ec,metalness:.35,roughness:.18,transmission:.15,emissive:0x075b7d,emissiveIntensity:.6}));orb.position.set(0,2.25,0);scene.add(orb);
var ring=new THREE.Mesh(new THREE.TorusGeometry(1.25,.025,8,90),mat(0x66e5ff,.22,.55,0x18a7d1));ring.position.copy(orb.position);ring.rotation.x=Math.PI/2.7;scene.add(ring);
populatePeople();
var rail=mat(0x21445b,.38,.55);for(var i=0;i<4;i++){var x=-8.7+i*5.8;box(scene,.06,.9,.06,rail,x,.42,-7.55);box(scene,5.5,.05,.06,rail,x+2.7,.82,-7.55);}
updateCamera();resize();fallback.hidden=true;canvas.hidden=false;loading.hidden=true;
}
function updateCamera(){var target=new THREE.Vector3(0,1,0);camera.position.set(target.x+zoom*Math.sin(azimuth)*Math.cos(elevation),target.y+zoom*Math.sin(elevation),target.z+zoom*Math.cos(azimuth)*Math.cos(elevation));camera.lookAt(target);}
function resize(){if(!renderer||!stage)return;var w=Math.max(1,stage.clientWidth),h=Math.max(1,stage.clientHeight);renderer.setSize(w,h,false);camera.aspect=w/h;camera.updateProjectionMatrix();}
function tick(t){if(disposed||!renderer)return;raf=requestAnimationFrame(tick);if(document.hidden)return;if(reduced&&t-last<500)return;last=t;agents.forEach(function(g){var p=g.userData.phase+t*.001;g.userData.arms[0].rotation.x=Math.sin(p*1.4)*.24-.2;g.userData.arms[1].rotation.x=Math.cos(p*1.3)*.2-.2;g.userData.legs[0].rotation.x=Math.sin(p*.7)*.035;g.userData.legs[1].rotation.x=-Math.sin(p*.7)*.035;});scene.children.forEach(function(o){if(o.geometry&&o.geometry.type==="IcosahedronGeometry")o.rotation.y=t*.00018;});renderer.render(scene,camera);}
function pick(ev){var r=canvas.getBoundingClientRect();mouse.x=((ev.clientX-r.left)/r.width)*2-1;mouse.y=-((ev.clientY-r.top)/r.height)*2+1;raycaster.setFromCamera(mouse,camera);var hits=raycaster.intersectObjects(agents,true);for(var i=0;i<hits.length;i++){var a=hits[i].object;while(a&&!a.userData.agent)a=a.parent;if(a&&a.userData.agent){showDetail(a.userData.agent.userData.person);return;}}}
function down(e){drag={x:e.clientX,y:e.clientY,az:azimuth,el:elevation};canvas.setPointerCapture(e.pointerId);}
function move(e){if(!drag)return;azimuth=drag.az-(e.clientX-drag.x)*.006;elevation=Math.max(.25,Math.min(1.25,drag.el+(e.clientY-drag.y)*.004));updateCamera();}
function up(e){if(!drag)return;var moved=Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y);drag=null;if(moved<7)pick(e);}
canvas.addEventListener("pointerdown",down);canvas.addEventListener("pointermove",move);canvas.addEventListener("pointerup",up);canvas.addEventListener("pointercancel",function(){drag=null;});
canvas.addEventListener("wheel",function(e){e.preventDefault();zoom=Math.max(9,Math.min(24,zoom+e.deltaY*.012));updateCamera();},{passive:false});
root.querySelector("[data-hq3d-zoom-in]").addEventListener("click",function(){zoom=Math.max(9,zoom-1.4);updateCamera();});
root.querySelector("[data-hq3d-zoom-out]").addEventListener("click",function(){zoom=Math.min(24,zoom+1.4);updateCamera();});
root.querySelector("[data-hq3d-reset]").addEventListener("click",function(){zoom=15;azimuth=.72;elevation=.78;updateCamera();});
if(window.ResizeObserver)new ResizeObserver(resize).observe(stage);else window.addEventListener("resize",resize);
document.addEventListener("visibilitychange",function(){if(!document.hidden&&renderer)resize();});
function cleanup(){disposed=true;if(raf)cancelAnimationFrame(raf);if(renderer)renderer.dispose();canvas.removeEventListener("pointerdown",down);canvas.removeEventListener("pointermove",move);}
window.addEventListener("pagehide",cleanup,{once:true});
import("https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.js").then(function(mod){if(disposed)return;THREE=mod;build();raf=requestAnimationFrame(tick);}).catch(function(){fallbackMode("تعذّر تحميل محرك 3D. لوحة المقر وبطاقات الموظفين تظل متاحة بالكامل.");});
var staff=document.getElementById("staff");if(staff&&window.MutationObserver)new MutationObserver(function(){if(!scene)return;populatePeople();}).observe(staff,{childList:true,subtree:true});
})();