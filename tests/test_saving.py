"""Another program (like OneDrive) holds a file open while the app saves it."""
import ctypes,json,sys,tempfile,threading,time;from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'src'));import export_store as E
k=ctypes.windll.kernel32;k.CreateFileW.restype=ctypes.c_void_p
def hold(path,seconds):
    h=k.CreateFileW(str(path),0x80000000,1,None,3,0,None)   # shares reading only, as sync tools do
    threading.Thread(target=lambda:(time.sleep(seconds),k.CloseHandle(ctypes.c_void_p(h)))).start()
with tempfile.TemporaryDirectory() as t:
    p=Path(t)/'picks.json';E.atomic_json(p,{'n':0})
    for s in (.3,1.2):
        hold(p,s);a=time.time()
        try:E.atomic_json(p,{'n':s});print('held',s,'s: saved after',round(time.time()-a,2),'s',json.loads(p.read_text()))
        except OSError:raise SystemExit('a held file broke saving')
        time.sleep(s+.2)
    assert json.loads(p.read_text())=={'n':1.2} and len(list(Path(t).iterdir()))==1;print('SAVING OK')
