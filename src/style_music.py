"""Beat grid, drop and musical ending of a song, so knocks land on the beat."""
import subprocess
from pathlib import Path
import numpy as np
import imageio_ffmpeg
FFMPEG=imageio_ffmpeg.get_ffmpeg_exe();FLAGS=getattr(subprocess,'CREATE_NO_WINDOW',0);SR=22050;HOP=110;SIZE=512

def samples(path):
    data=subprocess.run([FFMPEG,'-hide_banner','-nostdin','-loglevel','error','-i',str(path),'-vn','-ac','1','-ar',str(SR),'-f','s16le','-'],capture_output=True,creationflags=FLAGS,timeout=120).stdout
    if len(data)<SR*2*5:raise ValueError(f'Could not read music from {Path(path).name}')
    return np.frombuffer(data,np.int16).astype(np.float32)/32768

def song(path):
    a=samples(path);duration=len(a)/SR;seconds=int(duration)
    windows=np.lib.stride_tricks.sliding_window_view(a,SIZE)[::HOP];shape=np.hanning(SIZE).astype(np.float32);freq=np.fft.rfftfreq(SIZE,1/SR)
    bands={'hat':freq>7000,'clap':(freq>1500)&(freq<5000),'low':freq<180};levels={k:np.empty(len(windows),np.float32) for k in bands}
    for s in range(0,len(windows),4000):
        spectrum=np.abs(np.fft.rfft(windows[s:s+4000]*shape,axis=1))
        for name,mask in bands.items():levels[name][s:s+4000]=spectrum[:,mask].mean(1)
    x=(np.arange(len(windows))*HOP+SIZE/2)/SR
    rms=np.array([20*np.log10(np.sqrt((a[t*SR:(t+1)*SR]**2).mean())+1e-5) for t in range(seconds)])
    low=np.array([20*np.log10(levels['low'][int(t*SR/HOP):int((t+1)*SR/HOP)].mean()+1e-5) for t in range(seconds)])
    loud=np.percentile(rms,70);bass=np.percentile(low,70)
    # The song is musically over at the end of its last loud stretch.
    last=max((t for t in range(seconds-2) if (rms[t:t+3]>loud-7).all()),default=seconds-3)+3;end=min(duration,float(last))
    drop=None
    for t in range(4,min(46,seconds-6)):
        if low[t:t+3].min()>bass-9 and low[max(0,t-4):t].mean()<bass-14:
            i,j=int((t-1)*SR/HOP),int((t+2)*SR/HOP);piece=levels['low'][i:j];drop=float(x[i+int(np.argmax(piece>.45*piece.max()))]);break
    lead=drop or 0;inside=(x>lead)&(x<end);xx=x[inside]
    def hits(name):
        d=np.maximum(0,np.diff(np.log1p(100*levels[name]),prepend=0))[inside];return np.where(d>np.percentile(d,90),d,0)
    def fit(d,period):return np.sum(d*np.exp(2j*np.pi*xx/period))
    fast=hits('hat')+hits('clap');keep=fast>0;xs,ds=xx[keep],fast[keep]
    early=xs<xs[0]+60;coarse=np.exp(np.linspace(np.log(.17),np.log(.34),7000))
    score=np.concatenate([abs(np.exp(2j*np.pi*xs[early][None]/coarse[s:s+500,None])@ds[early]) for s in range(0,len(coarse),500)])
    best=coarse[score.argmax()]
    fine=np.arange(best-.0006,best+.0006,.000002);fine=fine[np.argmax([abs(np.sum(ds*np.exp(2j*np.pi*xs/q))) for q in fine])]
    strength=float(abs(np.sum(ds*np.exp(2j*np.pi*xs/fine)))/ds.sum());step=fine if fine>=.24 else fine*2
    phase=(np.angle(fit(fast,fine))/(2*np.pi)*fine)%fine
    if step!=fine:
        clap=(np.angle(fit(hits('clap'),step))/(2*np.pi)*step)%step;phase=(phase+fine*round((clap-phase)/fine))%step
    quiet=[t for t in range(int(lead)+20,int(end)-2) if rms[t]<loud-6 and rms[t-1]>=loud-6]
    return dict(path=str(path),duration=duration,end=end,drop=drop,beat=float(step),phase=float(phase),strength=strength,breaks=quiet,level=float(10*np.log10((a**2).mean()+1e-9)))
