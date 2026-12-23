"""FPS Clipper Studio window."""
import base64,ctypes,os,sys,threading
os.environ.setdefault('QT_LOGGING_RULES','qt.multimedia.*=false')
from datetime import datetime
from pathlib import Path
from PyQt6.QtCore import QByteArray,QEasingCurve,QPropertyAnimation,QRect,QRectF,Qt,QTimer,pyqtSignal
from PyQt6.QtGui import QColor,QGuiApplication,QIcon,QImage,QKeySequence,QPainter,QPen,QPixmap,QShortcut
from PyQt6.QtWidgets import (QApplication,QBoxLayout,QButtonGroup,QCheckBox,QComboBox,QDialog,QDoubleSpinBox,QFileDialog,QFrame,QGraphicsOpacityEffect,QGridLayout,QHBoxLayout,QLabel,QLineEdit,QMainWindow,QScrollArea,QSizePolicy,QSlider,QStackedWidget,QVBoxLayout,QWidget)
import capcut_draft,style_config
from app_core import Core,DATA,DEFAULTS,GAMES,OUTPUT,SPEEDS,clock
from app_widgets import *
from export_store import atomic_json
VERSION='5.0'

def rows(*items,spacing=8,margins=(0,0,0,0),vertical=False):
    box=(QVBoxLayout if vertical else QHBoxLayout)();box.setContentsMargins(*margins);box.setSpacing(spacing)
    for item in items:
        if item is None:box.addStretch(1)
        elif isinstance(item,QWidget):box.addWidget(item)
        else:box.addLayout(item)
    return box
def scrolling(content,width=860):
    """A page column that scrolls and stays a comfortable reading width."""
    area=QScrollArea();area.setWidgetResizable(True);area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);holder=QWidget();outer=QHBoxLayout(holder);outer.setContentsMargins(28,20,28,28);inner=QWidget();inner.setMaximumWidth(width);inner.setLayout(content);outer.addWidget(inner,1);outer.addStretch(0);area.setWidget(holder);return area

class SliderRow(QWidget):
    changed=pyqtSignal(float)
    def __init__(self,title,low,high,step,value,unit='s',digits=2,help=''):
        super().__init__();self.step=step;self.unit=unit;self.digits=digits;self.slider=QSlider(Qt.Orientation.Horizontal);self.slider.setRange(round(low/step),round(high/step));self.slider.setAccessibleName(title);self.slider.wheelEvent=lambda e:e.ignore()
        self.shown=label('',17,True,head=True);self.shown.setAlignment(Qt.AlignmentFlag.AlignRight);box=QGridLayout(self);box.setContentsMargins(0,8,0,8);box.setVerticalSpacing(6);box.addWidget(label(title,14),0,0);box.addWidget(self.shown,0,1);box.addWidget(self.slider,1,0,1,2)
        if help:box.addWidget(label(help,13,soft=True,wrap=True),2,0,1,2)
        self.slider.valueChanged.connect(self.moved);self.set(value)
    def value(self):return round(self.slider.value()*self.step,4)
    def set(self,value):self.slider.setValue(round(value/self.step));self.write()
    def write(self):self.shown.setText(f'{self.value():.{self.digits}f}{self.unit}')
    def moved(self,_):self.write();self.changed.emit(self.value())

class Note(QLabel):
    """Short message that fades in over the window and leaves by itself."""
    def __init__(self,parent):
        super().__init__(parent);self.setWordWrap(True);self.setStyleSheet(f'background:{RAISED};border:1px solid #434A57;border-radius:10px;padding:12px 18px;font-size:14px;color:{TEXT};');self.effect=QGraphicsOpacityEffect(self);self.setGraphicsEffect(self.effect);self.fade=QPropertyAnimation(self.effect,b'opacity',self,duration=180);self.gone=QTimer(self,singleShot=True);self.gone.timeout.connect(self.leave);self.hide()
    def say(self,text):
        self.setText(text);self.setFixedWidth(min(560,self.parent().width()-60,self.fontMetrics().horizontalAdvance(text)+46));self.adjustSize();self.move((self.parent().width()-self.width())//2,self.parent().height()-self.height()-108);self.show();self.raise_();self.fade.stop();self.fade.setStartValue(0.);self.fade.setEndValue(1.);self.fade.start();self.gone.start(max(3500,len(text)*65))
    def leave(self):self.fade.stop();self.hide()

class MarkIcon(QDialog):
    """Draw a box around your own kill icon, for games other than Apex."""
    def __init__(self,parent,image,game):
        super().__init__(parent);self.setWindowTitle('Mark your kill icon');self.image=image;self.game=game;self.box=None;self.first=None;self.setStyleSheet(SHEET+f'QDialog{{background:{INK};}}');data=image.convert('RGB');self.picture=QPixmap.fromImage(QImage(data.tobytes(),data.width,data.height,data.width*3,QImage.Format.Format_RGB888).copy()).scaledToWidth(1000,Qt.TransformationMode.SmoothTransformation);self.canvas=QLabel();self.canvas.setPixmap(self.picture);self.canvas.setCursor(Qt.CursorShape.CrossCursor);self.canvas.mousePressEvent=self.down;self.canvas.mouseMoveEvent=self.drag
        self.keep=button('Save this icon',self.save,main=True);self.keep.setEnabled(False);self.setLayout(rows(label('Drag a tight box around your own kill confirmation. Avoid names, the shared kill feed and icons that are always on screen.',14,wrap=True),self.canvas,rows(None,button('Cancel',self.reject),self.keep),vertical=True,spacing=14,margins=(20,20,20,20)))
    def down(self,e):self.first=e.position()
    def drag(self,e):
        a,b=self.first,e.position();self.box=QRectF(a,b).normalized();m=QPixmap(self.picture);p=QPainter(m);p.setPen(QPen(QColor(KNOCK),2));p.drawRect(self.box);p.end();self.canvas.setPixmap(m);self.keep.setEnabled(self.box.width()>6 and self.box.height()>6)
    def save(self):
        import game_profiles
        w,h=self.picture.width(),self.picture.height();r=self.box.intersected(QRectF(0,0,w,h))
        try:game_profiles.save_pattern(self.game,self.image,(r.x()/w,r.y()/h,r.width()/w,r.height()/h));self.accept()
        except ValueError as error:self.parent().note.say(str(error))

class Window(QMainWindow):
    frame_ready=pyqtSignal(object,str)
    def __init__(self,core=None):
        super().__init__();self.core=core or Core();self.pictures=Pictures();self.chain=False;self.free=None;self.setWindowTitle('FPS Clipper Studio');self.setMinimumSize(980,620);self.setStyleSheet(SHEET)
        icon_file=Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'studio.ico'
        if icon_file.exists():self.setWindowIcon(QIcon(str(icon_file)))
        root=QWidget();root.setObjectName('root');self.setCentralWidget(root);self.pages=QStackedWidget();self.tabs=QButtonGroup(self);head=rows(spacing=10,margins=(28,12,28,0));head.addWidget(Wordmark());head.addSpacing(26)
        for n,name in enumerate(['Clips','My style','Finished edits','Settings']):
            b=button(name);b.setProperty('tab',True);b.setCheckable(True);self.tabs.addButton(b,n);head.addWidget(b)
        head.addStretch(1);self.tabs.button(0).setChecked(True);self.tabs.idClicked.connect(self.go)
        self.pages.addWidget(self.clips_page());self.pages.addWidget(self.style_page());self.pages.addWidget(self.edits_page());self.pages.addWidget(self.settings_page())
        root.setLayout(rows(head,self.pages,self.bottom(),vertical=True,spacing=0));self.note=Note(root);self.frame_ready.connect(self.mark_frame)
        c=self.core;c.clips_changed.connect(self.show_clips);c.status_changed.connect(self.show_status);c.message.connect(self.note.say);c.edit_finished.connect(self.edit_done)
        for key,action in [('Ctrl+Z',self.undo),('Ctrl+F',self.search.setFocus),('F5',self.scan)]:QShortcut(QKeySequence(key),self,activated=action)
        self.place();self.show_clips();self.show_status(c.last or c.describe(False));QTimer.singleShot(200,self.dark_title)

    # ----- window -----
    def place(self):
        saved=self.core.prefs.get('window')
        if saved and self.restoreGeometry(QByteArray(base64.b64decode(saved))):return
        screens=QGuiApplication.screens();home=next((s for s in screens if s!=QGuiApplication.primaryScreen() and s.geometry().height()>s.geometry().width()),QGuiApplication.primaryScreen()).availableGeometry();w,h=min(1360,home.width()-80),min(1500 if home.height()>home.width() else 900,home.height()-90);self.setGeometry(home.x()+(home.width()-w)//2,home.y()+max(40,(home.height()-h)//3),w,h)
    def showEvent(self,event):super().showEvent(event);QTimer.singleShot(0,self.show_clips)
    def dark_title(self):
        try:v=ctypes.c_int(1);ctypes.windll.dwmapi.DwmSetWindowAttribute(int(self.winId()),20,ctypes.byref(v),4);color=ctypes.c_int(0x13100F);ctypes.windll.dwmapi.DwmSetWindowAttribute(int(self.winId()),35,ctypes.byref(color),4)
        except (AttributeError,OSError):pass
    def resizeEvent(self,event):
        super().resizeEvent(event);self.note.leave();tall=self.width()<1080 or self.height()>self.width()*1.05
        if tall!=getattr(self,'tall',None):
            self.tall=tall;self.split.setDirection(QBoxLayout.Direction.TopToBottom if tall else QBoxLayout.Direction.LeftToRight);self.split.setStretch(0,5 if tall else 6);self.split.setStretch(1,4 if tall else 5);self.columns.setDirection(self.split.direction());self.columns.setSpacing(18 if tall else 56)
    def go(self,page):
        self.note.leave();self.pages.setCurrentIndex(page);self.tabs.button(page).setChecked(True)
        if page!=0 and self.player.playing():self.player.toggle()
        if page==2:self.fill_edits()
        if page==3:self.show_capcut()
    def closeEvent(self,event):
        self.player.stop();self.pictures.forget_queue();self.core.save_prefs(window=base64.b64encode(bytes(self.saveGeometry())).decode());super().closeEvent(event)

    # ----- clips -----
    def clips_page(self):
        page=QWidget();self.folder_button=button('',self.choose_folder,tip='Choose your recordings folder');self.search=QLineEdit();self.search.setPlaceholderText('Search by date');self.search.setClearButtonEnabled(True);self.search.setMaximumWidth(210);self.search.textChanged.connect(lambda *_:self.show_clips());self.filter=QButtonGroup(self);picks=rows(spacing=2)
        for n,name in enumerate(['All','Kept','Removed']):b=button(name);b.setProperty('pick',True);b.setCheckable(True);self.filter.addButton(b,n);picks.addWidget(b)
        self.filter.button(0).setChecked(True);self.filter.idClicked.connect(lambda *_:self.show_clips());self.wall=Wall(self.pictures);self.wall.selectionModel().currentChanged.connect(self.selected);self.wall.doubleClicked.connect(lambda *_:self.player.toggle());self.wall.remove.connect(self.remove);self.wall.play.connect(self.play)
        left=QWidget();left.setLayout(rows(rows(self.folder_button,None,picks,self.search),self.wall,vertical=True,spacing=12));self.player=Player(self.core.prefs.get('muted',True));self.player.trimmed.connect(self.trimmed);self.player.ended.connect(self.next_clip);self.player.position.connect(lambda t:self.strip.mark(self.current,t));self.current=None
        self.title=label('',18,True,head=True);self.facts=label('',13,soft=True);self.play_button=icon('play',self.play,'Play or pause (Space)');self.sound=icon('mute' if self.player.audio.isMuted() else 'sound',self.mute,'Sound on or off');self.remove_button=button('Remove',self.remove,tip='Leave this clip out of your edits (Delete)');self.untrim=button('Reset trim',lambda:self.core.untrim(self.current),flat=True)
        self.all_button=button('Play all',self.play_all,flat=True,tip='Play every kept clip in order');self.back=icon('left',lambda:self.core.move(self.current,-1),'Move earlier');self.forward=icon('right',lambda:self.core.move(self.current,1),'Move later');self.use_moment=button('Use this moment',self.use,tip='Make a clip around the current position');self.mark=button('Mark kill icon',self.grab_frame,tip='Teach the scanner your kill icon in this game')
        side=QWidget();side.setLayout(rows(self.player,rows(self.play_button,self.sound,self.all_button,None,self.use_moment,self.mark,self.untrim,self.back,self.forward,self.remove_button,spacing=4),rows(self.title,self.facts,None,button('Open a recording',self.open_recording,flat=True)),vertical=True,spacing=8));side.setMinimumHeight(330)
        self.split=QBoxLayout(QBoxLayout.Direction.LeftToRight);self.split.setSpacing(20);self.split.addWidget(left,6);self.split.addWidget(side,5);self.strip=Strip();self.strip.pick.connect(self.pick);page.setLayout(rows(self.split,self.strip,vertical=True,spacing=10,margins=(28,16,28,6)));self.update_actions();return page
    def visible(self):
        text=self.search.text().strip().lower();which=self.filter.checkedId();return [c for c in self.core.clips if (which==0 or c['kept']==(which==1)) and (not text or text in (c['when']+' '+Path(c['file']).stem).lower())]
    def show_clips(self):
        items=self.visible();self.wall.empty='No clips match.' if self.core.clips else Wall.empty;keep=self.current;self.wall.model().show(items);kept=self.core.kept();self.strip.show_clips(kept);folder=self.core.folder;self.folder_button.setText(folder.name or str(folder));self.folder_button.setToolTip(str(folder));removed=len(self.core.clips)-len(kept)
        for n,(name,count) in enumerate([('All',len(self.core.clips)),('Kept',len(kept)),('Removed',removed)]):self.filter.button(n).setText(f'{name} {count}' if self.core.clips else name)
        clip=self.core.find(keep) if keep else None
        if clip:
            row=self.wall.model().row(keep)
            if row>=0 and self.wall.currentIndex().row()!=row:self.wall.selectionModel().blockSignals(True);self.wall.setCurrentIndex(self.wall.model().index(row));self.wall.selectionModel().blockSignals(False)
            self.player.refresh(clip);self.strip.mark(keep)
        elif items and not self.free and self.isVisible():self.wall.setCurrentIndex(self.wall.model().index(0));self.open_clip(items[0],False)
        self.update_actions()
    def selected(self,index,_=None):
        clip=index.data(Clips.ROLE) if index.isValid() else None
        if clip and clip['id']!=self.current:self.open_clip(clip)
    def open_clip(self,clip,play=True):self.free=None;self.current=clip['id'];self.player.show_clip(clip,play);self.strip.mark(clip['id']);self.update_actions()
    def pick(self,key,moment):
        clip=self.core.find(key);row=self.wall.model().row(key);self.chain=False
        if key!=self.current:self.open_clip(clip,False)
        if row>=0:self.wall.setCurrentIndex(self.wall.model().index(row));self.wall.scrollTo(self.wall.model().index(row))
        self.player.jump(moment) if self.player.waiting is None else setattr(self.player,'waiting',moment)
    def update_actions(self):
        clip=self.core.find(self.current) if self.current else None;has=bool(clip or self.free);self.play_button.setEnabled(has);self.all_button.setEnabled(bool(self.core.kept()))
        for w in (self.remove_button,self.back,self.forward):w.setVisible(not self.free);w.setEnabled(bool(clip))
        self.use_moment.setVisible(bool(self.free));self.mark.setVisible(self.core.game!='apex' and has);self.untrim.setVisible(bool(clip and clip['trimmed']))
        if clip:self.remove_button.setText('Remove' if clip['kept'] else 'Put back');self.title.setText(clip['when']);self.facts.setText(f'{clip["damage"] or "Unknown"} damage  ·  {clip["length"]:.1f}s')
        elif self.free:self.title.setText(Path(self.free['file']).stem);self.facts.setText('Find your moment, then use it as a clip')
        else:self.title.setText('Pick a clip to watch it' if self.core.clips else '');self.facts.setText('')
    def play(self):self.chain=False;self.player.toggle();QTimer.singleShot(60,self.play_look)
    def play_look(self):self.play_button.setText(ICON['pause' if self.player.playing() else 'play'])
    def play_all(self):
        kept=self.core.kept();start=next((c for c in kept if c['id']==self.current),kept[0]);self.chain=True;self.current=None;self.open_clip(start);self.play_look()
    def next_clip(self):
        self.play_look()
        if not self.chain:return
        kept=self.core.kept();at=next((n for n,c in enumerate(kept) if c['id']==self.current),-1)
        if 0<=at<len(kept)-1:self.open_clip(kept[at+1])
        else:self.chain=False
    def mute(self):
        now=not self.player.audio.isMuted();self.player.audio.setMuted(now);self.sound.setText(ICON['mute' if now else 'sound']);self.core.save_prefs(muted=now)
    def remove(self):
        keys=self.wall.chosen() or ([self.current] if self.current else []);keys=[k for k in keys if self.core.find(k)]
        if not keys:return
        kept=self.core.find(keys[0])['kept'];self.core.toggle(keys);self.note.say(('Removed' if kept else 'Put back')+(f' {len(keys)} clips' if len(keys)>1 else ' 1 clip')+'. Ctrl+Z to undo.')
    def undo(self):
        self.note.say('Undone.' if self.core.undo() else 'Nothing to undo.')
    def trimmed(self,start,end):
        if self.current:self.core.trim(self.current,start,end)
    def choose_folder(self):
        path=QFileDialog.getExistingDirectory(self,'Choose your recordings folder',str(self.core.folder))
        if path:self.player.stop();self.current=None;self.core.set_folder(path);self.scan() if not self.core.clips else None
    def open_recording(self):
        path,_=QFileDialog.getOpenFileName(self,'Open a recording',str(self.core.folder),'Videos (*.mp4 *.mkv *.mov *.webm);;All files (*.*)')
        if not path:return
        import media
        try:length=media.probe(path)['duration']
        except Exception:self.note.say('That file could not be opened as a video.');return
        self.current=None;self.wall.clearSelection();self.free={'file':path,'in':0,'out':length,'source_duration':length,'events':[],'id':'free'};self.player.show_clip(self.free,False);self.update_actions()
    def use(self):
        key=self.core.add_manual(self.free['file'],self.player.media.position()/1000,self.free['source_duration']);self.free=None;self.open_clip(self.core.find(key));self.note.say('Clip added. Drag the ends of the bar to trim it.')
    def grab_frame(self):
        clip=self.free or self.core.find(self.current);at=self.player.media.position()/1000
        def work():
            import media
            try:self.frame_ready.emit(media.frame(clip['file'],at,1280),'')
            except Exception as error:self.frame_ready.emit(None,str(error))
        threading.Thread(target=work,daemon=True).start()
    def mark_frame(self,image,error):
        if image is None:self.note.say('That frame could not be read. Move a little and try again.');return
        if MarkIcon(self,image,self.core.game).exec():self.note.say('Saved. Scan again and check the matches.')
        self.update_actions()

    # ----- bottom bar -----
    def bottom(self):
        bar=QWidget();bar.setObjectName('bottom');bar.setStyleSheet(f'QWidget#bottom{{background:{PANEL};}}');self.progress=Bar();self.state=label('',15,True);self.detail=label('',13,soft=True);self.stop_button=button('Stop',self.core.stop);self.scan_button=button('Scan',self.scan,tip='Look for new knocks (F5)');self.export_button=button('Export timeline',lambda:self.core.launch('export'),tip='Save these clips as a new timeline for Resolve and CapCut');self.make=button('Make my edit',self.make_edit,main=True,tip='Scan anything new, then build the finished video in your style');self.see=button('Open edit',self.open_edit);self.see.hide()
        words=rows(self.state,self.detail,vertical=True,spacing=1);bar.setLayout(rows(self.progress,rows(words,None,self.see,self.stop_button,self.export_button,self.scan_button,self.make,spacing=8,margins=(28,14,28,16)),vertical=True,spacing=0));return bar
    def show_status(self,s):
        self.state.setText(s['title']);self.state.setStyleSheet(f'font-size:15px;font-weight:600;color:{KNOCK if s["kind"]=="error" else TEXT};');self.detail.setText(s['detail']);self.progress.set(s['part'] if s['busy'] else None);busy=s['busy'];self.stop_button.setVisible(busy)
        for w in (self.scan_button,self.export_button,self.make):w.setEnabled(not busy)
        self.export_button.setEnabled(not busy and bool(self.core.kept()));self.see.setVisible(s['kind']=='done');self.folder_button.setEnabled(not busy);self.scan_button.setText('Resume scan' if self.core.scan_state.get('stage')=='stopped' else 'Scan')
        if busy:self.make.setText('Making…' if s['kind']=='edit' else 'Make my edit')
        else:self.make.setText('Make my edit')
    def scan(self):self.core.launch('scan')
    def make_edit(self):
        if not self.core.make_edit() and self.core.game=='apex' and not any(Path(x).is_file() for x in style_config.load_style()['songs'] if x):self.go(1)
    def edit_done(self,result):self.finished=result;self.note.say(f'Done. {result["clips"]} clips, {clock(result["seconds"])} long.');self.fill_edits()
    def open_edit(self):self.go(2)

    # ----- my style -----
    def style_page(self):
        self.style=style_config.load_style();s=self.style;box=rows(vertical=True,spacing=4);left=box;self.saver=QTimer(self,singleShot=True,interval=350);self.saver.timeout.connect(self.save_style);self.picture=Timing();self.picture.set(s['before_first_bullet'],s['after_knock']);self.song=label('',17,True,head=True);self.song.setWordWrap(True);box.addWidget(label('Every kill is cut like this',22,True,head=True));box.addWidget(self.picture);self.controls={}
        def slider(key,title,low,high,step,unit,digits,help=''):
            w=SliderRow(title,low,high,step,s[key],unit,digits,help);self.controls[key]=w;w.changed.connect(lambda *_:self.style_moved());return w
        grid=QGridLayout();grid.setHorizontalSpacing(36);grid.setVerticalSpacing(2)
        for n,w in enumerate([slider('before_first_bullet','Before your first bullet',.05,.5,.05,'s',2),slider('after_knock','After the knock',.1,1,.05,'s',2),slider('minimum_damage','Lowest damage',0,300,5,'',0),slider('max_kill_seconds','Slowest kill',1,8,.25,'s',2)]):grid.addWidget(w,n//2,n%2)
        box.addLayout(grid);box.addSpacing(18)
        logo_grid=QGridLayout();logo_grid.setHorizontalSpacing(36)
        for n,w in enumerate([slider('logo_after_clips','Clips before the logo',0,10,1,'',0),slider('tiktok_seconds','TikTok length',15,180,1,'s',0),slider('gun_volume_db','Gun sound',-20,20,1,' dB',0)]):logo_grid.addWidget(w,n//2,n%2)
        box.addLayout(logo_grid);box.addStretch(1);box=rows(vertical=True,spacing=4);box.addWidget(label('Song',22,True,head=True));line=rows(self.song,button('Choose song',self.choose_song));line.setStretch(0,1);box.addLayout(line);box.addWidget(label('Kills land on the beat and your logo ends on the drop. Pick more than one song for a longer edit.',13,soft=True,wrap=True));self.show_song();box.addSpacing(18);box.addWidget(label('Look',22,True,head=True))
        for key,title in [('blur_names','Blur your name and the kill feed'),('color_look','Titan colours'),('make_tiktok','Also make a vertical TikTok'),('fit_to_song','Leave out the weakest clips so it fits the song'),('end_logo','Show the logo again at the end')]:
            c=QCheckBox(title);c.setChecked(bool(s[key]));c.toggled.connect(lambda *_:self.style_moved());self.controls[key]=c;box.addWidget(c)
        self.logo_name=label('',13,soft=True);box.addSpacing(10);box.addLayout(rows(button('Change logo',self.choose_logo),button('Use my two_derr logo',self.reset_logo,flat=True),self.logo_name,None));self.show_logo();box.addStretch(1);self.columns=QBoxLayout(QBoxLayout.Direction.LeftToRight);self.columns.setSpacing(56);self.columns.addLayout(left,3);self.columns.addLayout(box,2);return scrolling(self.columns,1240)
    def style_moved(self):self.picture.set(self.controls['before_first_bullet'].value(),self.controls['after_knock'].value());self.saver.start()
    def save_style(self):
        for key,w in self.controls.items():self.style[key]=w.isChecked() if isinstance(w,QCheckBox) else int(w.value()) if key in ('minimum_damage','logo_after_clips','tiktok_seconds','gun_volume_db') else w.value()
        atomic_json(style_config.SETTINGS,self.style)
    def show_song(self):names=[Path(x).stem for x in self.style['songs'] if x];self.song.setText('  then  '.join(names) if names else 'No song yet')
    def show_logo(self):self.logo_name.setText(Path(self.style['logo']).name if self.style['logo'] else '')
    def choose_song(self):
        first=next((x for x in self.style['songs'] if x),'');paths,_=QFileDialog.getOpenFileNames(self,'Choose your song',str(Path(first).parent if first else Path.home()/'Music'),'Music (*.mp3 *.wav *.m4a *.flac *.ogg);;All files (*.*)')
        if paths:self.style['songs']=paths;self.show_song();self.save_style()
    def choose_logo(self):
        path,_=QFileDialog.getOpenFileName(self,'Choose a logo video','','Video (*.mov *.mp4 *.webm);;All files (*.*)')
        if path:self.style['logo']=path;self.show_logo();self.save_style()
    def reset_logo(self):self.style['logo']='';self.show_logo();self.save_style()

    # ----- finished edits -----
    def edits_page(self):self.edit_list=rows(vertical=True,spacing=10);return scrolling(self.edit_list,980)
    def fill_edits(self):
        while self.edit_list.count():
            item=self.edit_list.takeAt(0)
            if item.widget():item.widget().setParent(None);item.widget()
        found=self.core.finished_edits();self.edit_list.addWidget(label('Finished edits',22,True,head=True))
        if not found:self.edit_list.addWidget(label('Nothing here yet. Press Make my edit and it will show up here.',14,soft=True,wrap=True))
        for e in found:
            extra=[button('TikTok',lambda p=e['tiktok']:self.open(p))] if e.get('tiktok') and Path(e['tiktok']).is_file() else [];self.edit_list.addWidget(self.line(Path(e['video']).stem,f'{datetime.fromtimestamp(e["when"]):%b %d, %I:%M %p}  ·  {e["clips"]} clips  ·  {clock(e["seconds"])}',[button('Watch',lambda p=e['video']:self.open(p)),*extra,*self.capcut_button(e),button('Copy Resolve path',lambda p=e['timeline']:self.copy(p),flat=True),icon('folder',lambda p=e['folder']:self.open(p),'Open folder')],Path(e['folder'])/'cover.jpg'))
        lines=self.core.timelines()[:30]
        if lines:self.edit_list.addSpacing(16);self.edit_list.addWidget(label('Exported timelines',22,True,head=True));self.edit_list.addWidget(label('For Resolve, use File, Import, Timeline and paste the copied path. CapCut opens with one click.',13,soft=True))
        for t in lines:
            try:when=datetime.fromisoformat(t['created_at']).astimezone().strftime('%b %d, %I:%M %p')
            except ValueError:when=t['created_at']
            self.edit_list.addWidget(self.line(f'{t.get("name","Timeline")}  ·  {when}',f'{t["cuts"]} clips  ·  {clock(t["duration"])}',[*self.capcut_button(t),button('Copy Resolve path',lambda p=t['timeline']:self.copy(p),flat=True),icon('folder',lambda p=t['timeline']:self.open(str(Path(p).parent)),'Open folder')]))
        self.edit_list.addStretch(1)
    def line(self,title,detail,actions,cover=None):
        w=QFrame();w.setObjectName('line');w.setStyleSheet(f'QFrame#line{{background:{PANEL};border-radius:10px;}}');name=label(title,15,True);name.setWordWrap(True);words=rows(name,label(detail,13,soft=True,wrap=True),vertical=True,spacing=2);words.insertStretch(0,1);words.addStretch(1);parts=[words,*actions]
        if cover:
            shown=QPixmap(str(cover))
            if not shown.isNull():
                ratio=self.devicePixelRatioF();shown=shown.scaled(round(208*ratio),round(117*ratio),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation);shown.setDevicePixelRatio(ratio);picture=QLabel();picture.setPixmap(shown);picture.setFixedSize(208,117);parts.insert(0,picture)
        line=rows(*parts,spacing=6,margins=(12 if len(parts)>len(actions)+1 else 18,12,12,12));line.setStretch(parts.index(words),1)
        if len(parts)>len(actions)+1:line.insertSpacing(1,10)
        w.setLayout(line);return w
    def open(self,path):
        if Path(path).exists():os.startfile(str(path))
        else:self.note.say('That file was moved or deleted.')
    def copy(self,path):QGuiApplication.clipboard().setText(path);self.note.say('Copied. Paste it into the file box in Resolve.')

    def capcut_button(self,item):
        ready=[p for p in item.get('capcut',[]) if Path(p).is_dir()];return [button('Open in CapCut',lambda p=ready:self.open_capcut(p),tip='Add this as a CapCut project you can keep editing')] if ready else []
    def open_capcut(self,folders):
        try:new=self.core.send_to_capcut(folders)
        except OSError as error:self.note.say(f'CapCut could not get the project: {error.strerror or error}');return
        if new is None:self.note.say('CapCut was not found on this PC. Install it and open it once, or choose its projects folder under Settings.');return
        opened=capcut_draft.launch();self.note.say(('Added to CapCut. ' if new else 'Already in CapCut. ')+('Look for it in your projects.' if opened else 'Open CapCut and look in your projects.')+(' If CapCut was open, close and reopen it.' if new else ''))
    def show_capcut(self):found=self.core.capcut_folder();self.capcut_where.setText(str(found) if found else 'CapCut was not found on this PC yet.')
    def choose_capcut(self):
        path=QFileDialog.getExistingDirectory(self,'Choose the CapCut projects folder',str(self.core.capcut_folder() or Path.home()))
        if path:self.core.save_prefs(capcut=path);self.show_capcut()

    # ----- settings -----
    def settings_page(self):
        c=self.core;box=rows(vertical=True,spacing=6);game=QComboBox();game.addItems(list(GAMES.values()));game.setCurrentText(GAMES[c.game]);game.currentTextChanged.connect(lambda name:(self.player.stop(),setattr(self,'current',None),c.set_game(next(k for k,v in GAMES.items() if v==name)),self.update_actions()));speed=QComboBox();speed.addItems(SPEEDS);speed.setCurrentText(c.prefs.get('speed','Fast'));speed.currentTextChanged.connect(lambda v:c.save_prefs(speed=v));name=QLineEdit(c.name);name.editingFinished.connect(lambda:c.save_prefs(name=name.text().strip() or 'My Edit'))
        for w in (game,speed):w.wheelEvent=lambda e:e.ignore()
        def field(title,w,help=''):
            w.setMinimumWidth(250);text=rows(label(title,14),*([label(help,13,soft=True,wrap=True)] if help else []),vertical=True,spacing=2);line=rows(text,w,spacing=20,margins=(0,6,0,6));line.setStretch(0,1);box.addLayout(line)
        box.addWidget(label('Scanning',22,True,head=True));field('Game',game,'Other games need you to mark your kill icon once.');field('Scan speed',speed,'Low load is best while you play.');field('Name for edits and timelines',name)
        def number(key,title,low,high,step=1,digits=0,help=''):
            w=QDoubleSpinBox();w.setRange(low,high);w.setSingleStep(step);w.setDecimals(digits);w.setValue(float(c.config.get(key,DEFAULTS.get(key,0))));w.setKeyboardTracking(False);w.wheelEvent=lambda e:e.ignore();w.valueChanged.connect(lambda v:c.set_config(**{key:int(v) if not digits else round(v,digits)}));field(title,w,help)
        def check(key,title):
            w=QCheckBox(title);w.setChecked(bool(c.config.get(key,DEFAULTS[key])));w.toggled.connect(lambda v:c.set_config(**{key:v}));box.addWidget(w)
        number('manual_workers','Files scanned at once',0,12,help='0 picks for you.');check('recursive','Look in subfolders');check('all_files','Scan every video, whatever it is called');cpu=QCheckBox('Scan without the graphics card');cpu.setChecked(c.config.get('decoder')=='cpu');cpu.toggled.connect(lambda v:c.set_config(decoder='cpu' if v else 'auto'));box.addWidget(cpu)
        box.addSpacing(18);box.addWidget(label('Clips and exported timelines',22,True,head=True));box.addWidget(label('For Export timeline. Make my edit uses My style instead.',13,soft=True,wrap=True));number('before','Seconds before a knock',0,30,.25,2);number('after','Seconds after a knock',0,10,.25,2);number('minimum_damage','Lowest damage',0,1000,5);number('merge_gap','Join knocks this many seconds apart',0,60,.5,1);number('min_clip_length','Shortest clip',0,30,.25,2)
        for key,title in [('include_knocks','Knocks'),('include_kills','Eliminations'),('multi_exception','Keep fights with two or more enemies at any damage'),('allow_unknown','Keep kills with unreadable damage'),('merge_events','Join knocks that are close together')]:check(key,title)
        size=QComboBox();sizes={'1080p':(1920,1080),'1440p':(2560,1440),'4K':(3840,2160),'720p':(1280,720)};size.addItems(list(sizes));size.setCurrentText(next((k for k,v in sizes.items() if v==(c.config['width'],c.config['height'])),'1080p'));size.wheelEvent=lambda e:e.ignore();size.currentTextChanged.connect(lambda v:c.set_config(width=sizes[v][0],height=sizes[v][1]));field('Timeline size',size);rate=QComboBox();rate.addItems(['60','30']);rate.setCurrentText(str(c.config['fps']));rate.wheelEvent=lambda e:e.ignore();rate.currentTextChanged.connect(lambda v:c.set_config(fps=int(v)));field('Timeline frame rate',rate)
        box.addSpacing(18);self.where=label('',13,soft=True,wrap=True);self.where.setText(str(style_config.output_folder(style_config.load_style())));box.addWidget(label('Files',22,True,head=True));box.addWidget(self.where);box.addLayout(rows(button('Change where edits are saved',self.choose_output),button('Open log',lambda:self.open(str(DATA/'edit.log'))),None));self.capcut_where=label('',13,soft=True,wrap=True);self.show_capcut();box.addSpacing(18);box.addWidget(label('CapCut',22,True,head=True));box.addWidget(self.capcut_where);box.addLayout(rows(button('Choose CapCut projects folder',self.choose_capcut),None));box.addSpacing(10);box.addWidget(label(f'FPS Clipper Studio {VERSION}. Everything stays on this PC.',13,soft=True));box.addStretch(1);return scrolling(box)
    def choose_output(self):
        path=QFileDialog.getExistingDirectory(self,'Choose where edits are saved',str(Path.home()/'Videos'))
        if path:self.style['output']=path;self.save_style();self.where.setText(path)

def main():
    try:ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('FPSClipper.Studio')
    except (AttributeError,OSError):pass
    app=QApplication(sys.argv);app.setApplicationName('FPS Clipper Studio');window=Window();window.show();sys.exit(app.exec())
if __name__=='__main__':main()
