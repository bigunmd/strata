// One dedicated Worker per measurement. Float32 rounding matches add.rn.f32.
self.onmessage = ({data: [w, steps, high, low]}) => {
    const h = w / 2, fixed = new Uint8Array(w*h), radius = w / 32;
    let a = new Float32Array(w*h).fill(250);
    for (let y=0; y<h; ++y) {
        for (let x=0; x<w; ++x) {
            const i=y*w+x, dx=Math.min(x,w-x)-w*11/32, dy=y-h/2;
            const well = dx*dx+dy*dy <= radius*radius;
            fixed[i] = well || x===0 || y===0 || x===w-1 || y===h-1;
            if (well) a[i] = x<w/2 ? high : low;
        }
    }
    let b = a.slice();
    const f = Math.fround;
    for (let step=1; step<=steps; ++step) {
        for (let i=w; i<a.length-w; ++i) {
            if (fixed[i]) continue;
            const sum = f(f(a[i-w]+a[i+w]) + f(a[i-1]+a[i+1]));
            b[i] = a[i]*0.5 + sum*0.125;
        }
        const swap=a; a=b; b=swap;
        if (step % (steps/16) === 0) {
            const frame = new Uint8Array(160*80);
            for (let y=0; y<80; ++y) {
                for (let x=0; x<160; ++x) {
                    const p = a[Math.floor(y*h/80)*w+Math.floor(x*w/160)];
                    frame[y*160+x] = Math.round((p-100)*0.85);
                }
            }
            postMessage({fraction:step/steps, frame}, [frame.buffer]);
        }
    }
    postMessage({field:a}, [a.buffer]);
};
