"""Drawn pieces of the window: colours, buttons, clip wall, player, trim bar, timeline and timing picture."""
import hashlib,subprocess,sys
from pathlib import Path
from PySide6.QtCore import (QAbstractListModel,QEasingCurve,QModelIndex,QObject,QPointF,QRect,QRectF,QRunnable,QSize,Qt,QThreadPool,QTimer,QUrl,QVariantAnimation,Signal)
from PySide6.QtGui import (QColor,QFont,QFontMetrics,QImage,QLinearGradient,QPainter,QPainterPath,QPen,QPixmap,QPixmapCache)
from PySide6.QtMultimedia import QAudioOutput,QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (QAbstractItemView,QHBoxLayout,QLabel,QListView,QPushButton,QSizePolicy,QSlider,QStyle,QStyledItemDelegate,QVBoxLayout,QWidget)
from app_core import DATA,clock

INK='#0F1013';PANEL='#17191E';RAISED='#21242B';LINE='#2B2F38';TEXT='#ECEEF1';SOFT='#9CA3AF';FAINT='#6B7280'
CHROME='#F2F4F7';STEEL='#AAB2BE';KNOCK='#FF4B3A';SHIELDS=[(200,'#FF4B3A'),(150,'#A66CFF'),(0,'#3EA0FF')]
HEAD='Bahnschrift';BODY='Segoe UI Variable';ICONS='Segoe MDL2 Assets'
ICON={'play':'\uE768','pause':'\uE769','remove':'\uE74D','restore':'\uE72C','left':'\uE96F','right':'\uE970','folder':'\uE8B7','sound':'\uE767','mute':'\uE74F','stop':'\uE71A','open':'\uE8A7','copy':'\uE8C8','music':'\uE8D6','search':'\uE721','undo':'\uE7A7','cut':'\uE8C6','all':'\uE8FD'}
def font(size,bold=False,family=BODY,stretch=100):
    f=QFont(family);f.setPixelSize(size);f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal);f.setStretch(stretch);return f
ASSETS=(Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'assets').as_posix()
def shield(damage):return next(c for low,c in SHIELDS if (damage or 0)>=low) if damage else FAINT

SHEET=f'''
* {{ font-family:"{BODY}","Segoe UI"; font-size:14px; color:{TEXT}; outline:none; }}
QWidget#root, QStackedWidget, QScrollArea, QScrollArea>QWidget>QWidget {{ background:{INK}; border:none; }}
QToolTip {{ background:{RAISED}; color:{TEXT}; border:1px solid {LINE}; padding:6px 8px; }}
QLabel[soft="true"] {{ color:{SOFT}; }}
QPushButton {{ background:{RAISED}; border:1px solid {LINE}; border-radius:8px; padding:8px 14px; }}
QPushButton:hover {{ background:#2A2E37; border-color:#3A404C; }} QPushButton:pressed {{ background:#1C1F25; }}
QPushButton:focus {{ border-color:{STEEL}; }} QPushButton:disabled {{ color:#5A606B; background:{PANEL}; }}
QPushButton[flat="true"] {{ background:transparent; border-color:transparent; }} QPushButton[flat="true"]:hover {{ background:{RAISED}; }}
QPushButton[icon="true"] {{ font-family:"{ICONS}"; font-size:16px; padding:0; min-width:38px; min-height:38px; }}
QPushButton[main="true"] {{ color:#111317; font-weight:600; font-size:15px; padding:0 22px; min-height:44px; border:1px solid #FFFFFF; background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #FFFFFF,stop:.48 #D9DEE6,stop:.52 #BCC4D0,stop:1 #E9ECF1); }}
QPushButton[huge="true"] {{ font-family:"{HEAD}"; font-size:26px; min-height:68px; border-radius:14px; }}
QPushButton[main="true"]:hover {{ background:#FFFFFF; }} QPushButton[main="true"]:pressed {{ background:#C9D0DA; }}
QPushButton[main="true"]:disabled {{ color:#7B828E; background:{RAISED}; border-color:{LINE}; }}
QPushButton[add="true"] {{ font-weight:600; font-size:15px; min-height:26px; color:#FFFFFF; background:#D93A2B; border-color:{KNOCK}; }} QPushButton[add="true"]:hover {{ background:{KNOCK}; }} QPushButton[add="true"]:disabled {{ color:#7B828E; background:{RAISED}; border-color:{LINE}; }}
QPushButton[in="true"] {{ color:{TEXT}; background:{RAISED}; border-color:#434A57; }} QPushButton[in="true"]:hover {{ background:#2A2E37; }}
QPushButton[tab="true"] {{ font-family:"{HEAD}"; font-size:17px; background:transparent; border:none; border-bottom:2px solid transparent; border-radius:0; color:{SOFT}; padding:10px 4px 8px; margin:0 12px 0 0; }}
QPushButton[tab="true"]:hover {{ color:{TEXT}; }} QPushButton[tab="true"]:checked {{ color:{TEXT}; border-bottom-color:{KNOCK}; }} QPushButton[tab="true"]:focus {{ color:{TEXT}; }}
QPushButton[pick="true"] {{ padding:6px 12px; border-radius:7px; background:transparent; border-color:transparent; color:{SOFT}; }} QPushButton[pick="true"]:checked {{ background:{RAISED}; color:{TEXT}; border-color:{LINE}; }}
QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background:{PANEL}; border:1px solid {LINE}; border-radius:8px; padding:7px 10px; min-height:20px; selection-background-color:{KNOCK}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color:{STEEL}; }}
QComboBox::drop-down {{ border:none; width:30px; }} QComboBox::down-arrow {{ image:url("{ASSETS}/down.png"); width:12px; height:12px; }} QComboBox QAbstractItemView {{ background:{RAISED}; border:1px solid {LINE}; selection-background-color:#323743; padding:4px; }}
QCheckBox {{ spacing:10px; padding:5px 0; }} QCheckBox::indicator {{ width:18px; height:18px; border-radius:5px; border:1px solid #454C59; background:{PANEL}; }} QCheckBox::indicator:checked {{ background:{CHROME}; border-color:{CHROME}; image:url("{ASSETS}/check.png"); }} QCheckBox::indicator:focus {{ border-color:{STEEL}; }}
QSlider::groove:horizontal {{ height:4px; background:{LINE}; border-radius:2px; }} QSlider::sub-page:horizontal {{ background:{STEEL}; border-radius:2px; }}
QSlider::handle:horizontal {{ width:16px; height:16px; margin:-6px 0; border-radius:8px; background:{CHROME}; }} QSlider::handle:horizontal:hover {{ background:#FFFFFF; }}
QScrollBar:vertical {{ background:transparent; width:12px; margin:0; }} QScrollBar::handle:vertical {{ background:#343945; border-radius:4px; min-height:40px; margin:2px; }} QScrollBar::handle:vertical:hover {{ background:#4A515F; }}
QScrollBar:horizontal {{ background:transparent; height:12px; }} QScrollBar::handle:horizontal {{ background:#343945; border-radius:4px; min-width:40px; margin:2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width:0; height:0; }} QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
QListView {{ background:{INK}; border:none; }}
'''

def button(text,action=None,main=False,flat=False,tip=''):
    b=QPushButton(text);b.setCursor(Qt.CursorShape.PointingHandCursor)
    if main:b.setProperty('main',True)
    if flat:b.setProperty('flat',True)
    if tip:b.setToolTip(tip);b.setAccessibleName(tip)
    if action:b.clicked.connect(lambda *_:action())
    return b
def icon(name,action,tip,flat=True):
    b=button(ICON[name],action,flat=flat,tip=tip);b.setProperty('icon',True);return b
def label(text='',size=14,bold=False,soft=False,head=False,wrap=False):
    l=QLabel(text);l.setFont(font(size,bold,HEAD if head else BODY));l.setStyleSheet(f'font-family:"{HEAD if head else BODY}";font-size:{size}px;font-weight:{600 if bold else 400};color:{SOFT if soft else TEXT};');l.setWordWrap(wrap);return l

# ---------- pictures ----------
class Pictures(QObject):
    """Loads one small picture per clip, quietly, and keeps it on disk for next time."""
    ready=Signal(str)
    def __init__(self):
        super().__init__();self.pool=QThreadPool();self.pool.setMaxThreadCount(2);self.asked=set();self.folder=DATA/'thumbs';Bridge.instance();QPixmapCache.setCacheLimit(160*1024)
    def name(self,path,moment):return hashlib.sha1(f'{path}|{moment:.2f}'.encode()).hexdigest()[:20]
    def get(self,path,moment):
        key=self.name(path,moment);found=QPixmapCache.find(key)
        if found:return found
        if key not in self.asked:self.asked.add(key);self.pool.start(Picture(self,key,path,moment))
    def forget_queue(self):self.pool.clear()
class Picture(QRunnable):
    def __init__(self,owner,key,path,moment):super().__init__();self.owner,self.key,self.path,self.moment=owner,key,path,moment;self.image=None
    def run(self):
        file=self.owner.folder/(self.key+'.jpg')
        try:
            if not file.exists():
                import imageio_ffmpeg
                file.parent.mkdir(parents=True,exist_ok=True)
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-nostdin','-loglevel','error','-threads','1','-ss',f'{max(0,self.moment-.25):.3f}','-i',str(self.path),'-an','-frames:v','1','-vf','crop=iw*0.62:ih*0.62,scale=400:-2','-q:v','4','-y',str(file)],
                    capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.IDLE_PRIORITY_CLASS)
            image=QImage(str(file))
            if not image.isNull():Bridge.instance().done.emit(self.owner,self.key,image)
        except (OSError,subprocess.SubprocessError,RuntimeError):pass
class Bridge(QObject):
    """Hands finished pictures to the window's own thread, where pixmaps have to be made."""
    done=Signal(object,str,QImage);_one=None
    @classmethod
    def instance(cls):
        if cls._one is None:cls._one=cls();cls._one.done.connect(cls._one.keep)
        return cls._one
    def keep(self,owner,key,image):QPixmapCache.insert(key,QPixmap.fromImage(image));owner.ready.emit(key)

def rounded(p,rect,radius):
    path=QPainterPath();path.addRoundedRect(QRectF(rect),radius,radius);p.setClipPath(path)

# ---------- clip wall ----------
class Clips(QAbstractListModel):
    ROLE=Qt.ItemDataRole.UserRole
    def __init__(self):super().__init__();self.items=[]
    def rowCount(self,parent=QModelIndex()):return 0 if parent.isValid() else len(self.items)
    def data(self,index,role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():return None
        clip=self.items[index.row()]
        if role==self.ROLE:return clip
        if role in (Qt.ItemDataRole.AccessibleTextRole,Qt.ItemDataRole.ToolTipRole):return f'{clip["when"]}\n{clip["damage"] or "unknown"} damage, {clip["length"]:.1f} seconds'+(', in your video' if clip['picked'] else '')
    def show(self,items):
        if [i['id'] for i in items]==[i['id'] for i in self.items]:
            self.items=items
            if items:self.dataChanged.emit(self.index(0),self.index(len(items)-1))
        else:self.beginResetModel();self.items=items;self.endResetModel()
    def row(self,key):return next((n for n,c in enumerate(self.items) if c['id']==key),-1)
BOX=24
def tick(p,r,on,over=False):
    """The one sign for "this is in": a box with a check."""
    p.setPen(QPen(QColor(KNOCK if on else ('#FFFFFF' if over else '#C3C9D3')),2));p.setBrush(QColor(KNOCK) if on else QColor(12,13,16,170));p.drawRoundedRect(QRectF(r).adjusted(1,1,-1,-1),7,7)
    if on:
        pen=QPen(QColor('#FFFFFF'),3.2);pen.setCapStyle(Qt.PenCapStyle.RoundCap);pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin);p.setPen(pen);x,y,s=r.x(),r.y(),r.width();path=QPainterPath(QPointF(x+s*.27,y+s*.52));path.lineTo(x+s*.44,y+s*.69);path.lineTo(x+s*.74,y+s*.34);p.setBrush(Qt.BrushStyle.NoBrush);p.drawPath(path)
CAPTION=26
class Card(QStyledItemDelegate):
    def __init__(self,pictures,view):super().__init__(view);self.pictures=pictures;self.view=view;self.big=font(14,True);self.small=font(12)
    def sizeHint(self,option,index):return self.view.gridSize()
    @staticmethod
    def frame(rect):return rect.adjusted(5,5,-5,-5-CAPTION)
    @classmethod
    def box(cls,rect):r=cls.frame(rect);return QRect(r.left()+7,r.top()+7,BOX,BOX)
    @classmethod
    def play(cls,rect):r=cls.frame(rect);return QRect(r.right()-39,r.bottom()-39,32,32)
    def paint(self,p,option,index):
        clip=index.data(Clips.ROLE);r=self.frame(option.rect);on=clip['picked'];now=clip['id']==self.view.watching;over=bool(option.state&QStyle.StateFlag.State_MouseOver)
        p.save();p.setRenderHint(QPainter.RenderHint.Antialiasing);p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform);rounded(p,r,8);p.fillRect(r,QColor(RAISED));picture=self.pictures.get(clip['file'],clip['moment'])
        if picture:scaled=picture.size().scaled(r.size(),Qt.AspectRatioMode.KeepAspectRatioByExpanding);at=QRect(0,0,scaled.width(),scaled.height());at.moveCenter(r.center());p.setOpacity(1 if on or not self.view.some else .6 if over else .3);p.drawPixmap(at,picture);p.setOpacity(1)
        p.setClipping(False);tick(p,self.box(option.rect),on,over)
        if over or now:
            spot=self.play(option.rect);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(10,11,13,205));p.drawEllipse(spot);p.setBrush(QColor(CHROME));x,y=spot.center().x()+1,spot.center().y();p.drawPolygon([QPointF(x-5,y-7),QPointF(x-5,y+8),QPointF(x+8,y+.5)])
        if on or now or over:p.setBrush(Qt.BrushStyle.NoBrush);p.setPen(QPen(QColor(CHROME if now else KNOCK if on else '#4A515F'),2.5 if on or now else 1.5));p.drawRoundedRect(QRectF(r).adjusted(1,1,-1,-1),7,7)
        words=QRect(r.left()+2,r.bottom()+2,r.width()-4,CAPTION);p.setFont(self.big);p.setPen(QColor(TEXT));p.drawText(words,Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignLeft,f'{clip["damage"]} dmg' if clip['damage'] else ('By hand' if clip.get('manual') else 'Kill'))
        p.setFont(self.small);p.setPen(QColor(SOFT));p.drawText(words,Qt.AlignmentFlag.AlignVCenter|Qt.AlignmentFlag.AlignRight,clip['when'].split(',')[0]);p.restore()
class Wall(QListView):
    """Click a picture to put it in or take it out. Its play button, or the arrow keys, show it."""
    pick=Signal(str);watch=Signal(str);show_only=Signal(str);play=Signal()
    def __init__(self,pictures):
        super().__init__();self.watching=None;self.some=False;self.empty='';self.setViewMode(QListView.ViewMode.IconMode);self.setResizeMode(QListView.ResizeMode.Adjust);self.setMovement(QListView.Movement.Static);self.setUniformItemSizes(True);self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel);self.verticalScrollBar().setSingleStep(28);self.setMouseTracking(True);self.setAccessibleName('Clips');self.setGridSize(QSize(170,126));self.setModel(Clips());self.setItemDelegate(Card(pictures,self))
        self.pending=QTimer(self,singleShot=True,interval=30);self.pending.timeout.connect(self.viewport().update);pictures.ready.connect(lambda *_:self.pending.isActive() or self.pending.start())
        self.glide=QVariantAnimation(self,duration=170);self.glide.setEasingCurve(QEasingCurve.Type.OutCubic);self.glide.valueChanged.connect(lambda v:self.verticalScrollBar().setValue(int(v)));self.goal=0
    def resizeEvent(self,event):
        room=self.viewport().width()-2;across=max(1,room//152);wide=room//across;size=QSize(wide,int((wide-10)*9/16)+10+CAPTION)
        if size!=self.gridSize():self.setGridSize(size)
        super().resizeEvent(event)
    def wheelEvent(self,event):
        delta=event.angleDelta().y()
        if not delta or event.modifiers():return super().wheelEvent(event)
        bar=self.verticalScrollBar();running=self.glide.state()==QVariantAnimation.State.Running;self.goal=max(bar.minimum(),min(bar.maximum(),(self.goal if running else bar.value())-delta*1.5));self.glide.stop();self.glide.setStartValue(float(bar.value()));self.glide.setEndValue(float(self.goal));self.glide.start();event.accept()
    def on_play(self,at,index):return Card.play(self.visualRect(index)).adjusted(-3,-3,5,5).contains(at)
    def mousePressEvent(self,event):
        at=event.position().toPoint();index=self.indexAt(at)
        if event.button()!=Qt.MouseButton.LeftButton or not index.isValid():return
        key=index.data(Clips.ROLE)['id'];play=self.on_play(at,index);self.setCurrentIndex(index);self.setFocus()
        if play:self.watch.emit(key)
        else:self.show_only.emit(key);self.pick.emit(key)
    def mouseDoubleClickEvent(self,event):self.mousePressEvent(event)
    def mouseMoveEvent(self,event):self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if self.indexAt(event.position().toPoint()).isValid() else Qt.CursorShape.ArrowCursor);super().mouseMoveEvent(event)
    def keyPressEvent(self,event):
        index=self.currentIndex();key=index.data(Clips.ROLE)['id'] if index.isValid() else None
        if event.key()==Qt.Key.Key_Space:self.play.emit()
        elif event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and key:self.pick.emit(key)
        elif event.key() in (Qt.Key.Key_Delete,Qt.Key.Key_Backspace) and key:
            if index.data(Clips.ROLE)['picked']:self.pick.emit(key)
        else:
            super().keyPressEvent(event);index=self.currentIndex()
            if index.isValid() and index.data(Clips.ROLE)['id']!=key:self.watch.emit(index.data(Clips.ROLE)['id'])
    def show_watching(self,key):self.watching=key;self.viewport().update()
    def paintEvent(self,event):
        super().paintEvent(event)
        if not self.model().rowCount() and self.empty:
            p=QPainter(self.viewport());p.setPen(QColor(SOFT));p.setFont(font(16));p.drawText(self.viewport().rect().adjusted(30,0,-30,0),Qt.AlignmentFlag.AlignCenter|Qt.TextFlag.TextWordWrap,self.empty)

# ---------- trim bar ----------
class Trim(QWidget):
    seek=Signal(float);changed=Signal(float,float)
    def __init__(self):super().__init__();self.setFixedHeight(46);self.setMouseTracking(True);self.start=self.end=self.low=0;self.high=1;self.now=0;self.marks=[];self.drag=None;self.setAccessibleName('Clip length');self.setToolTip('Drag the white ends to make the clip longer or shorter')
    def show_clip(self,clip):
        self.start,self.end=clip['in'],clip['out'];limit=float(clip.get('source_duration',clip['out']));room=max(1.5,(self.end-self.start)*.35);self.low=max(0,self.start-room);self.high=min(limit,self.end+room);self.marks=[r['event_seconds'] for r in clip.get('events',[]) if r['event_type']=='knock'];self.update()
    def x(self,t):return 12+(self.width()-24)*(t-self.low)/max(.01,self.high-self.low)
    def t(self,x):return max(self.low,min(self.high,self.low+(x-12)/max(1,self.width()-24)*(self.high-self.low)))
    def set_now(self,t):
        if abs(self.x(t)-self.x(self.now))>=.5:self.now=t;self.update()
    def paintEvent(self,_):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);a,b=self.x(self.start),self.x(self.end);p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(PANEL));p.drawRoundedRect(QRectF(12,9,self.width()-24,28),6,6);p.setBrush(QColor('#343A46'));p.drawRoundedRect(QRectF(a,9,b-a,28),6,6)
        p.setBrush(QColor(KNOCK))
        for mark in self.marks:x=self.x(mark);p.drawPolygon([QPointF(x-5,9),QPointF(x+5,9),QPointF(x,17)])
        p.setBrush(QColor(CHROME))
        for x in (a,b):p.drawRoundedRect(QRectF(x-4,5,8,36),4,4)
        p.setBrush(QColor(KNOCK));p.drawRect(QRectF(self.x(self.now)-1,9,2,28))
    def side(self,x):
        a,b=abs(x-self.x(self.start)),abs(x-self.x(self.end));return ('start' if a<=b else 'end') if min(a,b)<12 else None
    def mousePressEvent(self,e):self.drag=self.side(e.position().x()) or 'seek';self.mouseMoveEvent(e)
    def mouseMoveEvent(self,e):
        x=e.position().x();self.setCursor(Qt.CursorShape.SizeHorCursor if (self.drag in ('start','end') or self.side(x)) else Qt.CursorShape.PointingHandCursor)
        if not self.drag:return
        t=self.t(x)
        if self.drag=='start':self.start=min(t,self.end-.1)
        elif self.drag=='end':self.end=max(t,self.start+.1)
        self.now=t;self.update();self.seek.emit(t)
    def mouseReleaseEvent(self,_):
        if self.drag in ('start','end'):self.changed.emit(self.start,self.end)
        self.drag=None

# ---------- player ----------
class Player(QWidget):
    ended=Signal();trimmed=Signal(float,float);position=Signal(float)
    def __init__(self,muted=True):
        super().__init__();self.clip=None;self.waiting=None;self.target=None;self.tries=0;self.run=False;box=QVBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(8)
        self.video=QVideoWidget();self.video.setFixedHeight(225);self.video.setStyleSheet('background:#000;');box.addWidget(self.video)
        self.audio=QAudioOutput();self.audio.setMuted(muted);self.audio.setVolume(.8);self.media=QMediaPlayer();self.media.setAudioOutput(self.audio);self.media.setVideoOutput(self.video);self.media.mediaStatusChanged.connect(self.loaded)
        self.trim=Trim();self.trim.seek.connect(self.jump);self.trim.changed.connect(self.trimmed);box.addWidget(self.trim)
        self.tick=QTimer(self,interval=16);self.tick.setTimerType(Qt.TimerType.PreciseTimer);self.tick.timeout.connect(self.follow)
    def show_clip(self,clip,play=True):
        same=self.clip is not None and self.clip['file']==clip['file'];self.clip=clip;self.trim.show_clip(clip);self.run=play;start=clip['in'];self.trim.set_now(start)
        if same and self.media.mediaStatus() in (QMediaPlayer.MediaStatus.LoadedMedia,QMediaPlayer.MediaStatus.BufferedMedia,QMediaPlayer.MediaStatus.EndOfMedia):self.begin(start)
        else:
            # Stopping first matters: a file loaded while another is playing ignores its first seek.
            self.waiting=None;self.tick.stop();self.media.stop();self.waiting=start;self.media.setSource(QUrl.fromLocalFile(str(clip['file'])))
    def refresh(self,clip):self.clip=clip;self.trim.show_clip(clip)
    def loaded(self,status):
        if self.waiting is not None and status in (QMediaPlayer.MediaStatus.LoadedMedia,QMediaPlayer.MediaStatus.BufferedMedia):start,self.waiting=self.waiting,None;self.begin(start)
    def begin(self,start):
        self.media.setPosition(int(start*1000));self.target=start;self.tries=0
        if self.run:self.media.play();self.tick.start()
        else:self.media.pause()
    def playing(self):return self.media.playbackState()==QMediaPlayer.PlaybackState.PlayingState
    def toggle(self):
        if not self.clip:return
        if self.playing():self.run=False;self.media.pause();self.tick.stop()
        else:
            self.run=True;now=self.media.position()/1000
            if not self.clip['in']-.05<=now<self.clip['out']-.05:self.media.setPosition(int(self.clip['in']*1000))
            self.media.play();self.tick.start()
    def jump(self,t):self.target=None;self.run=False;self.media.pause();self.tick.stop();self.media.setPosition(int(t*1000));self.position.emit(t)
    def follow(self):
        if not self.clip or self.waiting is not None:return
        now=self.media.position()/1000
        if self.target is not None:
            # The first seek after loading a file is sometimes ignored, so ask again until it lands.
            if now<self.target-.4:
                self.tries+=1
                if self.tries%45==0:self.media.setPosition(int(self.target*1000))
                return
            self.target=None
        self.trim.set_now(now);self.position.emit(now)
        if now>=self.clip['out'] or self.media.mediaStatus()==QMediaPlayer.MediaStatus.EndOfMedia:self.media.pause();self.tick.stop();self.run=False;self.ended.emit()
    def stop(self):self.run=False;self.media.stop();self.tick.stop()

# ---------- timing picture ----------
class Timing(QWidget):
    """How one clip is cut: start, first bullet, knock, end. Follows the sliders."""
    def __init__(self):super().__init__();self.setFixedHeight(150);self.before=.25;self.after=.55;self.setAccessibleName('Picture of how each clip is timed')
    def set(self,before,after):self.before,self.after=before,after;self.update()
    def paintEvent(self,_):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);kill=1.6;total=2.9;w=self.width()-40;left=20;x=lambda t:left+t/total*w;begin=.55;start=begin-self.before if self.before<=.5 else .05;knock=begin+kill;end=min(total,knock+self.after);y=66;h=40
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(RAISED));p.drawRoundedRect(QRectF(x(0),y,w,h),6,6);p.setBrush(QColor('#3B4250'));p.drawRoundedRect(QRectF(x(start),y,x(end)-x(start),h),6,6)
        p.setPen(QPen(QColor(STEEL),2));shots=19
        for n in range(shots):sx=x(begin+(kill-.02)*n/(shots-1));p.drawLine(QPointF(sx,y+13),QPointF(sx,y+h-13))
        p.setPen(Qt.PenStyle.NoPen);p.setBrush(QColor(KNOCK));p.drawRoundedRect(QRectF(x(knock)-2,y-6,4,h+12),2,2);p.setBrush(QColor(CHROME))
        for t in (start,end):p.drawRoundedRect(QRectF(x(t)-3,y-4,6,h+8),3,3)
        p.setFont(font(13,True,HEAD));p.setPen(QColor(TEXT));flags=Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignBottom
        p.drawText(QRectF(x(begin)-70,y-34,140,22),flags,'First bullet');p.setPen(QColor(KNOCK));p.drawText(QRectF(x(knock)-70,y-34,140,22),flags,'Knock');p.setFont(font(13));p.setPen(QColor(SOFT));under=Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignTop
        p.drawText(QRectF(x((start+begin)/2)-60,y+h+12,120,22),under,f'{self.before:.2f}s');p.drawText(QRectF(x((knock+end)/2)-60,y+h+12,120,22),under,f'{self.after:.2f}s');p.drawText(QRectF(x(begin+kill/2)-90,y+h+12,180,22),under,'whole spray, never cut')

class Wordmark(QWidget):
    """The name in the same chrome as the logo."""
    def __init__(self):super().__init__();self.type=font(24,True,HEAD);self.setFixedSize(QFontMetrics(self.type).horizontalAdvance('FPS CLIPPER')+4,34);self.setAccessibleName('FPS Clipper')
    def paintEvent(self,_):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);shape=QPainterPath();shape.addText(QPointF(0,25),self.type,'FPS CLIPPER');shine=QLinearGradient(0,7,0,26)
        for at,color in ((0,'#FFFFFF'),(.46,'#C9D0DA'),(.52,'#7F8896'),(1,'#E6E9EE')):shine.setColorAt(at,QColor(color))
        p.fillPath(shape,shine)

class Bar(QWidget):
    """Thin progress line that glides instead of jumping."""
    def __init__(self):super().__init__();self.setFixedHeight(4);self.value=0.;self.shown=False;self.anim=QVariantAnimation(self,duration=350);self.anim.setEasingCurve(QEasingCurve.Type.OutCubic);self.anim.valueChanged.connect(self.go)
    def go(self,v):self.value=float(v);self.update()
    def set(self,part):
        self.shown=part is not None
        if part is None or part<self.value:self.anim.stop();self.go(part or 0);return
        self.anim.stop();self.anim.setStartValue(self.value);self.anim.setEndValue(float(part));self.anim.start()
    def paintEvent(self,_):
        if not self.shown:return
        p=QPainter(self);p.fillRect(self.rect(),QColor(LINE));p.fillRect(QRectF(0,0,self.width()*self.value,self.height()),QColor(KNOCK))

class Choice(QPushButton):
    """A big on/off tile: tick box, name and one line saying what you get."""
    def __init__(self,title,detail,on=False):super().__init__();self.title,self.detail=title,detail;self.setCheckable(True);self.setChecked(on);self.setCursor(Qt.CursorShape.PointingHandCursor);self.setMinimumHeight(86);self.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed);self.setAccessibleName(title);self.setAccessibleDescription(detail)
    def tell(self,detail):self.detail=detail;self.setAccessibleDescription(detail);self.update()
    def paintEvent(self,_):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);on=self.isChecked();p.setPen(QPen(QColor(KNOCK if on else STEEL if (self.underMouse() or self.hasFocus()) else LINE),2 if on else 1.4));p.setBrush(QColor('#201A1C' if on else PANEL));p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5,1.5,-1.5,-1.5),12,12);tick(p,QRect(22,(self.height()-BOX)//2,BOX,BOX),on,self.underMouse())
        p.setFont(font(18,True,HEAD));p.setPen(QColor(TEXT));p.drawText(QRect(68,14,self.width()-84,28),Qt.AlignmentFlag.AlignVCenter,self.title);p.setFont(font(13));p.setPen(QColor(SOFT));p.drawText(QRect(68,42,self.width()-84,32),Qt.AlignmentFlag.AlignTop|Qt.TextFlag.TextWordWrap,self.detail)

class Drop(QWidget):
    """The place to give the app videos: drop them on it, or click it."""
    clicked=Signal()
    def __init__(self):super().__init__();self.setFixedHeight(210);self.setCursor(Qt.CursorShape.PointingHandCursor);self.setFocusPolicy(Qt.FocusPolicy.StrongFocus);self.big='';self.small='';self.full=False;self.over=False
    def tell(self,big,small,full):self.big,self.small,self.full=big,small,full;self.setAccessibleName(f'{big}. {small}');self.update()
    def hover(self,on):self.over=on;self.update()
    def mouseReleaseEvent(self,e):
        if e.button()==Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()):self.clicked.emit()
    def keyPressEvent(self,e):self.clicked.emit() if e.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter,Qt.Key.Key_Space) else super().keyPressEvent(e)
    def paintEvent(self,_):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);hot=self.over or self.hasFocus();pen=QPen(QColor(KNOCK if self.over else STEEL if hot else '#4A515F'),2);pen.setStyle(Qt.PenStyle.SolidLine if self.full and not self.over else Qt.PenStyle.DashLine);p.setPen(pen);p.setBrush(QColor('#201A1C' if self.over else PANEL));p.drawRoundedRect(QRectF(self.rect()).adjusted(2,2,-2,-2),16,16)
        p.setFont(font(34,False,ICONS));p.setPen(QColor(CHROME if self.full else STEEL));middle=Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignVCenter;p.drawText(QRect(0,32,self.width(),46),middle,'\uE714');p.setFont(font(26,True,HEAD));p.setPen(QColor(TEXT));p.drawText(QRect(20,88,self.width()-40,40),middle,self.big)
        p.setFont(font(15));p.setPen(QColor(SOFT));p.drawText(QRect(30,132,self.width()-60,54),Qt.AlignmentFlag.AlignHCenter|Qt.AlignmentFlag.AlignTop|Qt.TextFlag.TextWordWrap,self.small)
