/* Isolated HQ visual prototype. Reads the already-rendered staff cards only;
   it makes no network requests and does not change existing HQ actions or APIs. */
(function(){
  "use strict";
  var root=document.getElementById("hq-immersive");
  if(!root)return;
  var world=root.querySelector(".hq3d-world");
  var detail=root.querySelector(".hq3d-detail");
  var scale=1, selected=null;
  var positions=[[20,22],[39,23],[60,22],[78,23],[20,68],[40,68],[60,68],[78,68]];
  function readStaff(){
    return Array.prototype.slice.call(document.querySelectorAll("#staff .emp")).map(function(node){
      var name=(node.querySelector("b")||node).textContent.trim();
      var meta=(node.querySelector(".mut")||{}).textContent||"";
      return {name:name,meta:meta};
    }).filter(function(x){return x.name;});
  }
  function render(){
    world.querySelectorAll(".hq3d-agent").forEach(function(el){el.remove();});
    var people=readStaff();
    if(!people.length)people=[{name:"فريق العمليات",meta:"بانتظار بيانات الموظفين"}];
    people.slice(0,12).forEach(function(person,i){
      var pos=positions[i%positions.length],button=document.createElement("button");
      button.type="button";button.className="hq3d-agent";button.style.left=pos[0]+"%";button.style.top=pos[1]+"%";
      button.setAttribute("aria-pressed","false");button.setAttribute("aria-label","تفاصيل "+person.name);
      button.innerHTML='<span class="hq3d-person" aria-hidden="true"><i class="hq3d-head"></i><i class="hq3d-hair"></i><i class="hq3d-body"></i><i class="hq3d-arm a"></i><i class="hq3d-arm b"></i><i class="hq3d-legs"></i></span><span class="hq3d-desk" aria-hidden="true"></span><span class="hq3d-name"></span>';
      button.querySelector(".hq3d-name").textContent=person.name;
      button.addEventListener("click",function(){
        root.querySelectorAll(".hq3d-agent").forEach(function(el){el.setAttribute("aria-pressed","false");});
        button.setAttribute("aria-pressed","true");selected=person;
        detail.innerHTML="";var strong=document.createElement("strong"),small=document.createElement("span");
        strong.textContent=person.name;small.textContent=person.meta||"بيانات الدور والحالة تُعرض من بطاقة الموظف الحالية.";
        detail.appendChild(strong);detail.appendChild(small);
      });
      world.appendChild(button);
    });
    if(!selected){detail.textContent="اضغط على أي موظف افتراضي لعرض بياناته الحالية من لوحة المقرّ.";}
  }
  function setScale(next){scale=Math.max(.72,Math.min(1.35,next));world.style.setProperty("--hq3d-scale",String(scale));}
  root.querySelector("[data-hq3d-zoom-in]").addEventListener("click",function(){setScale(scale+.12);});
  root.querySelector("[data-hq3d-zoom-out]").addEventListener("click",function(){setScale(scale-.12);});
  root.querySelector("[data-hq3d-reset]").addEventListener("click",function(){setScale(1);});
  render();
  var staff=document.getElementById("staff");
  if(staff&&window.MutationObserver){new MutationObserver(function(){if(readStaff().length)render();}).observe(staff,{childList:true,subtree:true});}
})();