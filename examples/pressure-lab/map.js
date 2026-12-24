const $ = id => document.getElementById(id);
const canvas = $('field'), ctx = canvas.getContext('2d');
const image = ctx.createImageData(canvas.width, canvas.height);
const colors = [[117,247,236],[35,158,232],[36,82,148],[18,40,60],
                [157,65,69],[250,120,60],[255,224,124]];
const palette = Array.from({length:3001}, (_, i) => {
    const band = Math.min(5, Math.floor(i/500)), t = i/500-band;
    return colors[band].map((a,j)=> Math.round(a*(1-t)+colors[band+1][j]*t));
});
let shown, playback, frames=[], finalField;
const model = () => ['width','steps','high','low'].map(id=>Number($(id).value));

function draw(t) {
    const [w,steps,high,low] = model();
    const full = t===16 && finalField;
    const grid = full || frames[t];
    if (!grid) return;
    const nx = full ? w : 160, ny = nx/2;
    const W=canvas.width, H=canvas.height, data=image.data;
    const values = full || Float32Array.from(grid, v=>100+v/0.85);
    shown = {values, nx, ny};
    // Bilinear reconstruction is for the preview only. Comparisons use the raw field.
    for (let y=0; y<H; ++y) {
        const sy=y*ny/H, iy=Math.floor(sy), a=iy*nx, b=Math.min(iy+1,ny-1)*nx;
        for (let x=0; x<W; ++x) {
            const sx=x*nx/W, i=Math.floor(sx), j=Math.min(i+1,nx-1);
            const u=values[a+i]+(sx-i)*(values[a+j]-values[a+i]);
            const v=values[b+i]+(sx-i)*(values[b+j]-values[b+i]);
            const p=u+(sy-iy)*(v-u);
            const offset=(y*W+x)*4, rgb=palette[Math.max(0,Math.min(3000,Math.round(10*(p-100))))];
            const delta=Math.abs(p-250);
            const contour=delta>6 && delta<Math.max(high-250,250-low)-1 &&
                Math.abs(delta-15*Math.round(delta/15))<0.45 ? 28 : 0;
            data[offset]=rgb[0]+contour; data[offset+1]=rgb[1]+contour;
            data[offset+2]=rgb[2]+contour; data[offset+3]=255;
        }
    }
    ctx.putImageData(image,0,0);
    ctx.fillStyle='#ffffff25';
    for(let y=0;y<H;y+=28) for(let x=0;x<W;x+=28) ctx.fillRect(x,y,2,2);
    for(const x of [11*W/32,21*W/32]) {
        ctx.beginPath(); ctx.arc(x,H/2,12,0,Math.PI*2);
        ctx.fillStyle='#11283b'; ctx.fill();
        ctx.lineWidth=4; ctx.strokeStyle='#fff'; ctx.stroke();
        ctx.beginPath(); ctx.arc(x,H/2,3,0,Math.PI*2);ctx.fillStyle='#fff';ctx.fill();
    }
    $('timeline').value=t;
    $('stepLabel').textContent='Step '+(steps*t/16).toLocaleString('en-US')+' / '+steps.toLocaleString('en-US');
    $('timeLabel').textContent=t===0?'Initial':t===16?'Final':Math.round(100*t/16)+'%';
}

function resetMap() {
    stop();
    const [w,steps,high,low]=model();
    $('highValue').textContent=$('p1').textContent=high+' bar';
    $('lowValue').textContent=$('p2').textContent=low+' bar';
    $('gridLabel').textContent=w+' × '+w/2;
    frames=[Uint8Array.from({length:160*80}, (_,i)=>{
        const dx=Math.min(i%160,160-i%160)-55, dy=Math.floor(i/160)-40;
        const p=dx*dx+dy*dy<=25 ? (i%160<80?high:low) : 250;
        return Math.round((p-100)*0.85);
    })];
    finalField=null;
    $('timeline').max=0;
    draw(0);
}
function stop() {
    clearInterval(playback);
    playback=null;
    $('play').textContent='▶';
}
function replay() {
    if (playback) return stop();
    let t=Number($('timeline').value);
    if (t===16) {t=0;draw(t);}
    $('play').textContent='Ⅱ';
    playback=setInterval(()=>{draw(++t); if(t===16)stop();},155);
}
$('play').onclick=replay;
$('timeline').oninput=e=>{stop(); draw(+e.target.value);};
canvas.onmousemove=e=>{
    const {values,nx,ny}=shown, x=Math.floor(e.offsetX*nx/canvas.clientWidth);
    const y=Math.floor(e.offsetY*ny/canvas.clientHeight);
    const p=values[y*nx+x];
    if (!Number.isFinite(p)) return;
    $('probe').hidden=false;
    $('probe').style.left=Math.min(canvas.clientWidth-110,e.offsetX+10)+'px';
    $('probe').style.top=Math.max(4,e.offsetY-34)+'px';
    $('probe').textContent=p.toFixed(1)+' bar';
};
canvas.onmouseleave=()=>{$('probe').hidden=true;};
