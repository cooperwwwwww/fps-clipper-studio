"""Every picked clip is used, in full, with no gaps, whatever the number of clips or songs."""
import random,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'))
import style_edit as E
random.seed(4);song=dict(path='a.mp3',beat=.42,phase=.1,drop=13.2,end=60.,breaks=[30.,58.],duration=62.,level=-14.)
style={**E.STYLE,'fit_to_song':False}
def clips(n):
    made=[]
    for i in range(n):
        first=10+i;knock=first+random.uniform(.4,3);c=dict(file=f'{i}.mp4',first=first,knock=knock,damage=random.randint(0,300),pause=0,clock=i,info=dict(width=2560,height=1440,duration=500.))
        if i%4==1:c['fixed']=(random.randint(0,90),random.randint(1,90))
        made.append(c)
    return made
for n in (1,2,3,4,12,90):
    for songs in ([],[song]*12):
        for logo in (0,240):
            s={**style,'end_logo':n>3};picks=clips(n);plan=E.arrange(picks,songs,s,logo);used=plan['clips'];assert sorted(c['file'] for c in used)==sorted(c['file'] for c in picks),(n,'clips lost')
            at=0
            for c in used:
                if plan['logo_at']==at and logo:at+=logo
                assert c['at']==at,(n,'gap');at+=c['frames'];mine=next(p for p in picks if p['file']==c['file']);assert abs(c['source']+c['lead']/60-mine['first'])<.02
                if mine.get('fixed'):assert (c['lead'],c['hold'])==mine['fixed'],'a hand-made length changed'
            if logo and plan['logo_at']==at:at+=logo
            if plan['ending'] is not None:assert plan['ending']==at;at+=logo
            assert plan['frames']>=at,(n,logo,plan['frames'],at)
            for a,b in zip(plan['music'],plan['music'][1:]):assert (b['at']-a['at'])/60<=62-a['start']+.5,(n,'silence between songs',round((b['at']-a['at'])/60-62+a['start'],2))
            if songs:last=plan['music'][-1];assert (plan['frames']-last['at'])/60+last['start']<=62+1.5,(n,'silence at the end',(plan['frames']-last['at'])/60+last['start'])
print('PICKS OK')
