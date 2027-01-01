'use strict';
// Les ancrages de la salle suivent la même projection 2560 × 1600 que le décor.
function salleProduction() {
  const scene = document.querySelector('#scene'), villa = document.querySelector('#villa');
  const decor = document.querySelector('#decor'), baie = document.querySelector('#baie');
  const economy=!!navigator.connection?.saveData;
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  scene.classList.toggle('sobre',economy);
  const annotation = document.querySelector('#focus');
  // Centre de lecture et ancrage des étiquettes dans le repère du rendu.
  const rooms={
    reception:[.196,.49,.184,.593,'Réception','✉'],
    atoi:[.273,.238,.275,.093,'Bureau','✎'],
    direction:[.519,.28,.523,.125,'Direction',''],
    technique:[.787,.358,.79,.223,'Technique','⚙'],
    production:[.473,.554,.471,.708,'Production',''],
    reporte:[.774,.522,.805,.522,'Archives','▤'],
    termine:[.738,.653,.721,.708,'Livrables','✓']
  };
  let target='production', flight;
  function anchor(el,a,b){
    el.style.left=a*100+'%';el.style.top=b*100+'%';
  }
  const labels={};
  function init(enter){
    for(const [key,[,,a,b,title,icon]] of Object.entries(rooms)){
      if(!icon)continue;
      const button=labels[key]=document.createElement('button');
      button.className='room '+key;
      button.dataset.room=key;
      anchor(button,a,b);
      const label=document.createElement('span'),count=document.createElement('b');
      label.textContent=title;
      button.append(icon,label,count);
      button.onclick=()=>enter(key);
      villa.append(button);
    }
  }
  function update(items,main,ready){
    for(const [key,button] of Object.entries(labels)){
      const n=key==='technique'?'':items.filter(t=>t.zone===key).length;
      button.querySelector('b').textContent=ready?n:'';
      const unit=key==='reception'?'dossier'+(n>1?'s':'')+' en attente d’affectation':
        key==='reporte'?'reporté'+(n>1?'s':''):'';
      button.classList.toggle('vide',key==='atoi'&&!n);
      button.title=(key==='atoi'?'Bureau de Thibaud · décisions':rooms[key][4])+(ready?' · '+n+' '+unit:'');
      button.setAttribute('aria-label',button.title);
      if(unit)button.querySelector('b').dataset.unite=key==='reception'?(n>1?'dossiers':'dossier'):(n>1?'reportés':'reporté');
    }
    document.querySelector('#poste').classList.toggle('occupe',!!main);
    document.querySelector('#parapheur').hidden=!items.some(t=>t.zone==='atoi');
    document.querySelector('#outil').textContent=({document:'▤',terminal:'>_',loupe:'⚲'})[main?.outil]||'';
    if(ready)startDecor();
  }
  let loading=false,started=false;
  function startDecor(){
    started=true;
    if(document.hidden||loading)return;
    loading=true;
    decor.src=economy?'sunset-mini.webp':'sunset.webp';
    load().catch(()=>{decor.hidden=false});
    const extra=document.querySelector('#terrasse');
    if(!economy){
      decor.decode().then(()=>{extra.src='sunset-terrasse.webp'}).catch(()=>{});
    }
  }
  function cancel(){
    flight?.remove();flight=null;
  }
  function move(from,to){
    if(!rooms[from]||!rooms[to]||reduced.matches||economy||document.hidden)return;
    cancel();
    const sheet=flight=document.createElement('i');
    sheet.className='dossier';villa.append(sheet);
    const point=([a,b])=>({left:a*100+'%',top:b*100+'%'});
    const bridge=([a])=>[a,.49+(a-.5)*.24];
    const path=[rooms[from],bridge(rooms[from]),bridge(rooms[to]),rooms[to]];
    const animation=sheet.animate(path.map(point),{duration:1450,easing:'ease-in-out'});
    animation.onfinish=()=>sheet.remove();
  }
  let painted;
  function ambiance(){
    const hour=new Date().getHours();
    let fixed=false;
    try{fixed=localStorage.getItem('atelier:soleil')==='fixe'}catch{}
    const period=fixed?'soir':hour<6||hour>=21?'nuit':hour<16?'matin':'soir';
    if(scene.dataset.heure!==period){
      scene.dataset.heure=period;
      if(painted)frame();
    }
    return fixed;
  }
  ambiance();
  setInterval(()=>{if(!document.hidden)ambiance()},60000);
  document.addEventListener('visibilitychange',()=>{
    scene.classList.toggle('pause',document.hidden);
    if(!document.hidden){ambiance();if(started)startDecor();frame()}
  });

  let x=0, y=0, zoom=1, before, previous, dragged=false;
  const pointers = new Map();

  // Le panorama est peint au redimensionnement, jamais dans la boucle de déplacement.
  function panorama(w,h) {
    const period=painted=scene.dataset.heure;
    const night=period==='nuit', morning=period==='matin';
    baie.width=w*density; baie.height=h*density;
    let c=baie.getContext('2d');
    if (!c) return;
    c.scale(density,density);
    let seed=381;
    const rnd=()=> (seed=seed*16807%2147483647)/2147483647;
    const horizon=h*.41, sun=w*(morning?.73:.863);
    const y=h*(night?.116:morning?.135:w>900?.142:.29);
    const radius=Math.min(w,h)*(night?.046:morning?.058:.081);
    const sky=c.createLinearGradient(0,0,0,h);
    const palette={
      matin:['#2b649e','#65bfdf','#ffdcac','#fff4d8','#86ddd8','#3d9bb1','#245476','#0e2442'],
      soir:['#593f76','#e76a82','#ffc079','#ffe395','#f78675','#78527b','#253559','#101932'],
      nuit:['#070c22','#151e49','#394580','#874c84','#334b83','#193456','#101b35','#080d1a']
    };
    [0,.16,.35,.41,.42,.61,.84,1].forEach((t,i)=>sky.addColorStop(t,palette[period][i]));
    c.fillStyle=sky;c.fillRect(0,0,w,h);
    const glow=c.createRadialGradient(sun,y,0,sun,y,h*(night?.23:.55));
    glow.addColorStop(0,night?'#98cfffaa':morning?'#fffbd9':'#ffd899');
    glow.addColorStop(.33,night?'#749dff38':morning?'#fff3d075':'#ff935587');
    glow.addColorStop(1,'#fa5d6300');
    c.fillStyle=glow;c.fillRect(0,0,w,h);
    c.fillStyle=night?'#e7f3ff':morning?'#fff9e2':'#ffe1a0';
    c.beginPath();c.arc(sun,y,radius,0,Math.PI*2);c.fill();
    if(night){
      c.fillStyle='#132048';
      c.beginPath();c.arc(sun+radius*.42,y-radius*.29,radius*.92,0,Math.PI*2);c.fill();
      for(let i=0;i<155;i++){
        c.fillStyle=i%4?'#b8e3ff88':'#fffde2';
        c.fillRect(rnd()*w,rnd()*h*.3,1.3,1.3);
      }
    }
    for(let i=0;i<60;i++){
      c.fillStyle=night?'#ac96ed12':morning?'#fffbea38':i%2?'#ffcdad29':'#ffc39826';
      c.beginPath();c.ellipse(rnd()*w,rnd()*h*.32,rnd()*w*.18,rnd()*3,0,0,7);c.fill();
    }
    for(let k=0;k<3;k++){
      for(let u=-10;u<w;){
        const width=7+rnd()*24, gap=Math.min(1,Math.abs(u-sun)/(w*.25));
        const top=horizon-(14+h*(.07+rnd()**3*.25)*gap)*(1-k*.19);
        c.fillStyle=(night?['#262349cc','#191f3aea','#101632']:morning?
          ['#507ca94d','#345a8177','#1b3655ac']:['#a6537759','#63376672','#46365dbb'])[k];
        c.fillRect(u,top,width,horizon-top);c.fillRect(u+3,top-5,width*.47,5);
        if(rnd()>.72)c.fillRect(u+width*.48,top-17,1,18);
        c.fillStyle=night?'#ffc487df':'#ffc4876b';
        for(let v=top+4;v<horizon;v+=6){
          if(rnd()>.38)c.fillRect(u+3,v,width*.23,1.3);
          if(rnd()>.72)c.fillRect(u+width*.64,v,width*.23,1.3);
        }
        c.fillStyle='#632e631f';c.fillRect(u,horizon,width,(horizon-top)*.69);
        u+=width+rnd()*8;
      }
    }
    for(let i=0;i<(economy?400:1500);i++){
      const v=rnd(), u=rnd()*w;
      c.fillStyle=Math.abs(u-sun)<rnd()*(.1+v*.45)*w?(night?'#9ccfff52':'#ffdd9e4a'):i%2?'#fff5ff18':'#130e351a';
      c.fillRect(u,horizon+v*h*.59,rnd()*(v*60+10),.5+v);
    }
    // Silhouettes des palmiers proches sur les côtés de la baie.
    function palm(x,y,k){
      c.save();c.translate(x,y);c.scale(k,k);
      c.fillStyle='#10142a';c.beginPath();c.moveTo(-5,0);c.quadraticCurveTo(-40,120,-32,420);
      c.lineTo(-8,420);c.quadraticCurveTo(-32,120,5,0);c.fill();
      for(let i=0;i<14;i++){
        c.save();c.scale(i%2?-1:1,1);c.rotate(-1.3+rnd()*2.2);
        const length=75+rnd()*126;
        for(let j=0;j<38;j++){
          const t=j/38, px=t*length, py=length*(1.17*t*t-.83*t);
          const f=length*.21*Math.sin(Math.PI*t)+4;
          c.beginPath();c.moveTo(px,py-2);c.lineTo(px+9,py+5*t);
          c.quadraticCurveTo(px+14,py+f*.42,px+f*.46,py+f);c.fill();
        }
        c.restore();
      }
      c.restore();
    }
    if(economy)return;
    const palms=document.querySelector('#palmes');
    palms.width=baie.width;palms.height=baie.height;
    c=palms.getContext('2d');
    if(!c)return;
    c.scale(density,density);
    palm(-6,h*.66,h/800);palm(w+7,h*.46,h/790);
  }

  const density=economy?1:Math.min(2,Math.ceil(devicePixelRatio||1));
  function frame() {
    if(document.hidden)return;
    const w=scene.clientWidth, h=scene.clientHeight;
    if(!w||!h)return;
    if(zoom>1.4)scene.classList.add('rapproche');
    if(zoom<1.28)scene.classList.remove('rapproche');
    const side=(w>=950||innerHeight<=540)&&annotation.offsetWidth?annotation.offsetWidth+34:0;
    const top=side||!annotation.offsetHeight?0:annotation.offsetHeight+22;
    const free=w-side, height=Math.max(100,h-top);
    baie.style.left=side+'px';baie.style.top=top+'px';
    baie.style.width=free+'px';baie.style.height=height+'px';
    document.querySelector('#palmes').style.cssText=baie.style.cssText;
    if(painted!==scene.dataset.heure||baie.width!==free*density||baie.height!==height*density)panorama(free,height);
    const bottom=66;
    const width=Math.max(150,Math.min(free*1.01, Math.max(100,height-bottom)*1.59));
    const aimX=side+free/2, aimY=top+(height-bottom)/2+7;
    const [tx,ty]=rooms[target];

    const k=width*zoom;
    const cx=.5+(tx-.5)*Math.min(1,zoom-1);
    const cy=.5+(ty-.5)*Math.min(1,zoom-1);
    villa.style.transform=`translate(${aimX+x-k*cx}px,${aimY+y-k*.625*cy}px)`;
    villa.style.width=k+'px';villa.style.height=(k*.625)+'px';
    // Le texte se déplie à ancrage constant. Les balises hors cadre s'effacent.
    const fade=t=>Math.min(1,Math.max(0,t));
    const reveal=fade((k-500)/120);
    villa.style.setProperty('--reveal',reveal);
    const ox=aimX+x-k*cx,oy=aimY+y-k*.625*cy;
    const visibility=(el,u,v,r)=>{
      const left=ox+k*u,top=oy+k*.625*v;
      const opacity=fade(Math.min(left-side-r,w-left-r,top-12,h-top-69)/14);
      el.style.opacity=opacity;
      el.style.visibility=opacity?'visible':'hidden';
    };
    for(const [key,button] of Object.entries(labels)){
      const [,,u,v]=rooms[key];
      visibility(button,u,v,21+reveal*(key==='reception'||key==='reporte'?83:46));
    }
    const gona=document.querySelector('#gona span');
    visibility(gona,.57,.34,30);
    gona.style.opacity*=fade((k-395)/90);
    visibility(document.querySelector('#poste span'),.40,.61,42);
  }
  function change(factor) {
    zoom=Math.min(3.4,Math.max(.7,zoom*factor));frame();
  }
  function reset(){zoom=1;target='production';x=y=0;frame()}
  function gesture(){
    const [a,b]=[...pointers.values()];
    return b?{x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.hypot(a.x-b.x,a.y-b.y)}:{...a,d:0};
  }
  scene.onpointerdown=e=>{
    if(e.target.closest('nav,#focus')||e.button!==0)return;
    dragged=pointers.size>0;
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    previous=gesture();
  };
  scene.onpointermove=e=>{
    if(!pointers.has(e.pointerId))return;
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    const p=gesture(), dx=p.x-previous.x, dy=p.y-previous.y;
    if(!dragged&&!p.d&&Math.hypot(dx,dy)<6)return;
    dragged=true;
    if(!scene.hasPointerCapture(e.pointerId)&&e.isTrusted)scene.setPointerCapture(e.pointerId);
    x+=dx;y+=dy;change(previous.d?p.d/previous.d:1);previous=p;
  };
  scene.onpointerleave=e=>{
    if(!scene.hasPointerCapture(e.pointerId))pointers.delete(e.pointerId);
  };
  scene.onpointerup=scene.onpointercancel=scene.onlostpointercapture=e=>{
    pointers.delete(e.pointerId);if(pointers.size)previous=gesture();
  };
  scene.addEventListener('click',e=>{
    if(dragged&&e.detail&&e.target.closest('#villa'))e.stopPropagation();
  },true);
  scene.addEventListener('wheel',e=>{e.preventDefault();change(Math.exp(-e.deltaY*.002))},{passive:false});
  scene.onkeydown=e=>{
    if(e.key==='Home')reset();
    if(e.key==='+'||e.key==='=')change(1.35);
    if(e.key==='-')change(1/1.35);
    const delta={ArrowLeft:[32,0],ArrowRight:[-32,0],ArrowUp:[0,32],ArrowDown:[0,-32]}[e.key];
    if(delta){e.preventDefault();x+=delta[0];y+=delta[1];frame()}
  };
  document.querySelector('#plus').onclick=()=>change(1.55);
  document.querySelector('#moins').onclick=()=>change(1/1.55);
  document.querySelector('#centre').onclick=reset;
  addEventListener('resize',frame);
  new ResizeObserver(frame).observe(scene);
  new ResizeObserver(frame).observe(annotation);
  // Même moteur que l'Atelier. Rendu unique de la texture, sans ticker actif au repos.
  // La balise img reste disponible sans WebGL et en mode économie.
  async function load(){
    if(economy||reduced.matches)return;
    await decor.decode();
    if(document.hidden)return;
    // Le rendu statique reste utilisable sans contexte accéléré ni moteur chargé.
    const surface=document.createElement('canvas');
    const gl=surface.getContext('webgl2',{failIfMajorPerformanceCaveat:true,alpha:true,
      premultipliedAlpha:true,stencil:true,preserveDrawingBuffer:true});
    if(!gl)return;
    const info=gl.getExtension('WEBGL_debug_renderer_info');
    if(info&&/swiftshader|llvmpipe|software/i.test(gl.getParameter(info.UNMASKED_RENDERER_WEBGL))){
      gl.getExtension('WEBGL_lose_context')?.loseContext();
      return;
    }
    if(!window.PIXI)await new Promise((resolve,reject)=>{
      const script=document.createElement('script');
      script.onload=resolve;script.onerror=reject;script.src='vendor/pixi.min.js';
      document.head.append(script);
    });
    if(document.hidden)return;
    const app=new PIXI.Application();
    await app.init({canvas:surface,context:gl,width:decor.naturalWidth,height:decor.naturalHeight,autoStart:false,backgroundAlpha:0,
                    preserveDrawingBuffer:true,preference:'webgl'});
    // Pixi prend sinon la largeur CSS courante du décor comme taille de texture.
    const image=new Image();
    image.src=decor.currentSrc;await image.decode();
    const sprite=new PIXI.Sprite(PIXI.Texture.from(image));
    sprite.width=app.screen.width;sprite.height=app.screen.height;
    app.stage.addChild(sprite);
    if(document.hidden){app.destroy();return}
    app.render();decor.after(app.canvas);decor.hidden=true;
    app.canvas.addEventListener('webglcontextlost',()=>{decor.hidden=false;app.canvas.hidden=true});
  }
  return {frame,reset,init,update,move,cancel,ambiance,open(room,mission){
    if(!before)before={x,y,zoom,target};
    if(rooms[room]){
      target=room;x=y=0;zoom=mission?2.55:2.08;
    }
    frame();
  },close(){
    if(before){({x,y,zoom,target}=before);before=null}
    frame();
  }};
}
