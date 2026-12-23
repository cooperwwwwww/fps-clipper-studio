"""Cooperative controls and an exclusive lock for this scanner only."""
from pathlib import Path
import msvcrt
import time

from runtime_paths import APP_ROOT
ROOT=APP_ROOT
STOP=ROOT/'stop-scan.request'
LOCK=ROOT/'scanner.lock'
_next_stop_poll=0

def acquire():
    handle=LOCK.open('a+b')
    if LOCK.stat().st_size==0:handle.write(b'0');handle.flush()
    handle.seek(0)
    try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:handle.close();return None
    return handle

def active():
    handle=acquire()
    if handle is None:return True
    release(handle);return False

def release(handle):
    handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1);handle.close()

def check_stop():
    global _next_stop_poll
    now=time.monotonic()
    if now<_next_stop_poll:return
    _next_stop_poll=now+.1
    if STOP.exists():raise InterruptedError('Scan stopped by user')
