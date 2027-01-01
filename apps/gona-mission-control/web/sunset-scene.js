'use strict';
// Les ancrages de la salle suivent la même projection 2560 × 1600 que le décor.
function salleProduction() {
  const scene = document.querySelector('#scene'), villa = document.querySelector('#villa');
  const decor = document.querySelector('#decor'), baie = document.querySelector('#baie');
  const annotation = document.querySelector('#focus');
  const poste = {x:.484, y:.575};
  let x=0, y=0, zoom=1, before, previous, dragged=false;
  const pointers = new Map();

  // Le panorama est peint au redimensionnement, jamais dans la boucle de déplacement.
  function panorama(w,h) {
    baie.width=w*2; baie.height=h*2;
    const c=baie.getContext('2d');
    if (!c) return;
    c.scale(2,2);
    let seed=381;
    const rnd=()=> (seed=seed*16807%2147483647)/2147483647;
    const horizon=h*.41, sun=w*(w>900?.863:.77), radius=Math.min(w,h)*.081;
    const sky=c.createLinearGradient(0,0,0,h);
    for(const [t,col] of [[0,'#593f76'],[.16,'#e76a82'],[.35,'#ffc079'],[.41,'#ffe395'],
      [.42,'#f78675'],[.61,'#78527b'],[.84,'#253559'],[1,'#101932']]) sky.addColorStop(t,col);
    c.fillStyle=sky;c.fillRect(0,0,w,h);
    const glow=c.createRadialGradient(sun,h*(w>900?.142:.29),0,sun,h*(w>900?.142:.29),h*.55);
    glow.addColorStop(0,'#ffec9f');glow.addColorStop(.33,'#ff935587');glow.addColorStop(1,'#fa5d6300');
    c.fillStyle=glow;c.fillRect(0,0,w,h);
    c.fillStyle='#fff5ca';c.beginPath();c.arc(sun,h*(w>900?.142:.29),radius,0,Math.PI*2);c.fill();
    for(let i=0;i<60;i++){
      c.fillStyle=i%2?'#ffcdad29':'#ffc39826';
      c.beginPath();c.ellipse(rnd()*w,rnd()*h*.32,rnd()*w*.18,rnd()*3,0,0,7);c.fill();
    }
    for(let k=0;k<3;k++){
      for(let u=-10;u<w;){
        const width=7+rnd()*24, gap=Math.min(1,Math.abs(u-sun)/(w*.25));
        const top=horizon-(14+h*(.07+rnd()**3*.25)*gap)*(1-k*.19);
        c.fillStyle=['#a6537759','#63376672','#46365dbb'][k];
        c.fillRect(u,top,width,horizon-top);c.fillRect(u+3,top-5,width*.47,5);
        if(rnd()>.72)c.fillRect(u+width*.48,top-17,1,18);
        c.fillStyle='#ffc4876b';
        for(let v=top+4;v<horizon;v+=6){
          if(rnd()>.38)c.fillRect(u+3,v,width*.23,1.3);
          if(rnd()>.72)c.fillRect(u+width*.64,v,width*.23,1.3);
        }
        c.fillStyle='#632e631f';c.fillRect(u,horizon,width,(horizon-top)*.69);
        u+=width+rnd()*8;
      }
    }
    for(let i=0;i<1800;i++){
      const v=rnd(), u=rnd()*w;
      c.fillStyle=Math.abs(u-sun)<rnd()*(.1+v*.45)*w?'#ffdd9e4a':i%2?'#fff5ff18':'#130e351a';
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
    palm(-6,h*.59,h/540);palm(w+7,h*.46,h/790);
  }

  function frame() {
    const w=scene.clientWidth, h=scene.clientHeight;
    if(!w||!h)return;
    if(zoom>1.4)scene.classList.add('rapproche');
    if(zoom<1.28)scene.classList.remove('rapproche');
    if(baie.width!==w*2||baie.height!==h*2)panorama(w,h);
    const narrow=w<581, panel=document.body.classList.contains('panel');
    const top=annotation.offsetHeight ? (narrow ? annotation.offsetHeight+17 : w<901 ? 94 : 6) : 0;
    const bottom=narrow||panel?63:25;
    const width=Math.max(150,Math.min(w*(narrow?1.16:1.1), Math.max(100,h-top-bottom)*1.65));
    const dx=!panel && !narrow ? Math.min(w*.087,Math.max(0,(w-width*.86)/2)) : 0;
    const aimX=w/2+dx, aimY=(h+top-bottom)*.5;
    const k=width*zoom;
    const cx=.5+(poste.x-.5)*Math.min(1,zoom-1);
    const cy=.48+(poste.y-.48)*Math.min(1,zoom-1);
    villa.style.transform=`translate(${aimX+x-k*cx}px,${aimY+y-k*.625*cy}px)`;
    villa.style.width=k+'px';villa.style.height=(k*.625)+'px';
  }
  function change(factor) {
    zoom=Math.min(3.4,Math.max(.7,zoom*factor));frame();
  }
  function reset(){zoom=1;x=y=0;frame()}
  function gesture(){
    const [a,b]=[...pointers.values()];
    return b?{x:(a.x+b.x)/2,y:(a.y+b.y)/2,d:Math.hypot(a.x-b.x,a.y-b.y)}:{...a,d:0};
  }
  scene.onpointerdown=e=>{
    if(e.target.closest('nav,#focus')||e.button!==0)return;
    if(!pointers.size)dragged=false;
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    previous=gesture();
  };
  scene.onpointermove=e=>{
    if(!pointers.has(e.pointerId))return;
    pointers.set(e.pointerId,{x:e.clientX,y:e.clientY});
    const p=gesture(), dx=p.x-previous.x, dy=p.y-previous.y;
    if(!dragged&&!p.d&&Math.hypot(dx,dy)<6)return;
    dragged=true;scene.setPointerCapture(e.pointerId);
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
  new ResizeObserver(frame).observe(scene);
  new ResizeObserver(frame).observe(annotation);
  // Même moteur que l'Atelier. Rendu unique de la texture, sans ticker actif au repos.
  // La balise img reste disponible sans WebGL et en mode économie.
  async function load(){
    if(!window.PIXI||navigator.connection?.saveData||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    await decor.decode();
    const app=new PIXI.Application();
    await app.init({width:decor.naturalWidth,height:decor.naturalHeight,autoStart:false,backgroundAlpha:0,
                    preserveDrawingBuffer:true,preference:'webgl'});
    // Pixi prend sinon la largeur CSS courante du décor comme taille de texture.
    const image=new Image();
    image.src=decor.currentSrc;await image.decode();
    const sprite=new PIXI.Sprite(PIXI.Texture.from(image));
    sprite.width=app.screen.width;sprite.height=app.screen.height;
    app.stage.addChild(sprite);
    app.render();decor.after(app.canvas);decor.hidden=true;
    app.canvas.addEventListener('webglcontextlost',()=>{decor.hidden=false;app.canvas.hidden=true});
  }
  load().catch(()=>{decor.hidden=false});
  return {frame,reset,open(){
    if(!before)before={x,y,zoom};
    x=y=0;zoom=1;frame();
  },close(){
    if(before){({x,y,zoom}=before);before=null}
    frame();
  }};
}
