"""FPS Clipper Studio window: give it videos, press Edit, done. Picking clips by hand is there for who wants it."""
import base64,ctypes,os,sys,threading
os.environ.setdefault('QT_LOGGING_RULES','qt.multimedia.*=false')
from datetime import datetime
from pathlib import Path
from PySide6.QtCore import QByteArray,QPropertyAnimation,QRectF,Qt,QTimer,Signal
from PySide6.QtGui import QColor,QGuiApplication,QIcon,QImage,QKeySequence,QPainter,QPen,QPixmap,QShortcut
from PySide6.QtWidgets import (QApplication,QBoxLayout,QButtonGroup,QCheckBox,QComboBox,QDialog,QFileDialog,QFrame,QGraphicsOpacityEffect,QGridLayout,QHBoxLayout,QLabel,QLineEdit,QMainWindow,QScrollArea,QSlider,QStackedWidget,QVBoxLayout,QWidget)
import capcut_draft,inputs,style_config
from app_core import Core,DATA,GAMES,SPEEDS,clock,day_name
from app_widgets import *
VERSION='7.1'
HOME,EXPORTS,SETTINGS,PICK,EXPORT=range(5);KINDS=' '.join('*'+k for k in inputs.KINDS)

def rows(*items,spacing=8,margins=(0,0,0,0),vertical=False):
    box=(QVBoxLayout if vertical else QHBoxLayout)();box.setContentsMargins(*margins);box.setSpacing(spacing)
    for item in items:
        if item is None:box.addStretch(1)
        elif isinstance(item,QWidget):box.addWidget(item)
        else:box.addLayout(item)
    return box
def scrolling(content,width=860,center=False):
    """A page column that scrolls and stays a comfortable reading width."""
    area=QScrollArea();area.setWidgetResizable(True);area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff);holder=QWidget();outer=QHBoxLayout(holder);outer.setContentsMargins(28,20,28,28);inner=QWidget();inner.setMaximumWidth(width);inner.setLayout(content);outer.addStretch(1 if center else 0);outer.addWidget(inner,20 if center else 1);outer.addStretch(1 if center else 0);area.setWidget(holder);return area

class SliderRow(QWidget):
    changed=Signal(float)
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

def many(n,word='clip'):return f'{n} {word}'+('' if n==1 else 's')

class Window(QMainWindow):
    frame_ready=Signal(object,str)
    def __init__(self,core=None):
        super().__init__();self.core=core or Core();self.pictures=Pictures();self.free=None;self.current=None;self.result=None;self.setWindowTitle('FPS Clipper Studio');self.setMinimumSize(980,740);self.setAcceptDrops(True);self.setStyleSheet(SHEET)
        icon_file=Path(getattr(sys,'_MEIPASS',Path(__file__).parent))/'studio.ico'
        if icon_file.exists():self.setWindowIcon(QIcon(str(icon_file)))
        root=QWidget();root.setObjectName('root');self.setCentralWidget(root);self.pages=QStackedWidget();self.tabs=QButtonGroup(self);head=rows(spacing=10,margins=(28,12,28,0));head.addWidget(Wordmark());head.addSpacing(26)
        for n,name in enumerate(['Make a video','My videos','Settings']):
            b=button(name);b.setProperty('tab',True);b.setCheckable(True);self.tabs.addButton(b,n);head.addWidget(b)
        head.addStretch(1);self.find_button=button('Find new kills',self.find_kills);self.tabs.button(0).setChecked(True);self.tabs.idClicked.connect(self.go)
        for page in (self.home_page(),self.exports_page(),self.settings_page(),self.pick_page(),self.export_page()):self.pages.addWidget(page)
        root.setLayout(rows(head,self.pages,vertical=True,spacing=0));self.note=Note(root);self.frame_ready.connect(self.mark_frame)
        c=self.core;c.clips_changed.connect(self.show_clips);c.status_changed.connect(self.show_status);c.message.connect(self.note.say);c.exported.connect(self.export_done);c.failed.connect(self.export_failed);[QShortcut(QKeySequence(k),self,activated=f) for k,f in (('F5',self.find_kills),('Ctrl+Z',self.undo),('Ctrl+Y',self.redo),('Ctrl+Shift+Z',self.redo))]
        self.place();self.show_home();self.show_song();self.show_clips();self.show_status(c.last or c.describe());QTimer.singleShot(200,self.dark_title)

    # ----- window -----
    def place(self):
        saved=self.core.prefs.get('window7')
        if saved and self.restoreGeometry(QByteArray(base64.b64decode(saved))):return
        screens=QGuiApplication.screens();home=next((s for s in screens if s!=QGuiApplication.primaryScreen() and s.geometry().height()>s.geometry().width()),QGuiApplication.primaryScreen()).availableGeometry();w,h=min(1100,home.width()-60),min(800,home.height()-90);self.setGeometry(home.x()+(home.width()-w)//2,home.y()+max(40,(home.height()-h)//3),w,h)
    def showEvent(self,event):super().showEvent(event);QTimer.singleShot(0,self.show_clips)
    def dark_title(self):
        try:v=ctypes.c_int(1);ctypes.windll.dwmapi.DwmSetWindowAttribute(int(self.winId()),20,ctypes.byref(v),4);color=ctypes.c_int(0x13100F);ctypes.windll.dwmapi.DwmSetWindowAttribute(int(self.winId()),35,ctypes.byref(color),4)
        except (AttributeError,OSError):pass
    def resizeEvent(self,event):
        super().resizeEvent(event);self.note.leave()
    def go(self,page):
        self.note.leave()
        if page in (HOME,PICK) and (self.core.exporting() or self.core.auto):page=EXPORT
        self.pages.setCurrentIndex(page);self.tabs.button(page if page<PICK else HOME).setChecked(True)
        if page==HOME:self.show_home()
        if page!=PICK and self.player.playing():self.player.toggle();self.play_look()
        if page==EXPORTS:self.fill_exports()
        if page==SETTINGS:self.show_capcut()
    def closeEvent(self,event):self.player.stop();self.pictures.forget_queue();self.core.save_prefs(window7=base64.b64encode(self.saveGeometry().data()).decode());super().closeEvent(event)

    # ----- the simple screen -----
    def home_page(self):
        c=self.core;self.drop=Drop();self.drop.clicked.connect(self.choose_folder);self.pick_files=button('Choose videos instead',self.choose_files,flat=True);want=c.prefs.get('outputs',['video','tiktok']);self.makes={};makes=rows(spacing=22)
        for key,name in (('video','YouTube video'),('tiktok','TikTok'),('capcut','CapCut project'),('resolve','Resolve timeline')):w=QCheckBox(name);w.setChecked(key in want);w.toggled.connect(self.makes_changed);self.makes[key]=w;makes.addWidget(w)
        makes.addStretch(1);self.home_song=label('',16,True,head=True);self.home_song.setWordWrap(True);self.home_no_song=button('No music',self.remove_song,flat=True);song=rows(self.home_song,self.home_no_song,button('Change song',self.choose_song));song.setStretch(0,1)
        self.edit_button=button('Edit',self.edit,main=True);self.edit_button.setProperty('huge',True);self.home_problem=label('',15,wrap=True);self.home_problem.setStyleSheet(f'font-size:15px;color:{KNOCK};');self.home_problem.hide();self.by_hand=button('I want to choose the clips myself',lambda:self.go(PICK),flat=True)
        def small(text):return label(text,13,soft=True)
        box=rows(self.drop,rows(None,self.pick_files,None),small('Song'),song,small('Make'),makes,self.home_problem,self.edit_button,rows(None,self.by_hand,None),vertical=True,spacing=8);box.insertSpacing(2,8);box.insertSpacing(5,10);box.insertSpacing(8,18);box.addStretch(1)
        inner=QWidget();inner.setMaximumWidth(720);inner.setLayout(box);page=QWidget();line=QHBoxLayout(page);line.setContentsMargins(28,28,28,20);line.addStretch(1);line.addWidget(inner,20);line.addStretch(1);return page
    def show_home(self,problem=''):
        found=self.core.videos();n=len(found);folder=self.core.folder;places={Path(f).parent for f in found}-{folder};inner=f' and {many(len(places),"folder")} inside it' if places and not self.core.files else ''
        self.drop.tell(f'{many(n,"video")} ready' if n else 'Drop your videos here',(f'From {folder.name or folder}{inner}. Click to choose another folder.' if n else 'Drop a folder or some videos, or click to choose a folder.'),bool(n));self.edit_button.setEnabled(bool(n) and any(w.isChecked() for w in self.makes.values()));self.by_hand.setVisible(bool(n))
        self.home_problem.setText(problem);self.home_problem.setVisible(bool(problem))
    def makes_changed(self,*_):self.core.save_prefs(outputs=[k for k,w in self.makes.items() if w.isChecked()]);self.show_home()
    def edit(self):
        wanted=[k for k,w in self.makes.items() if w.isChecked()];self.from_home=True
        if self.core.make_video(wanted,{} if self.core.prefs.get('logo_on',True) else {'logo_after_clips':0}):self.working()
        else:self.show_home('The app is still busy with something else. Wait a moment, then press Edit again.')
    def working(self):self.work_bar.set(0);self.work_part.setText('0%');self.work_text.setText('Starting');self.steps.setCurrentIndex(1);self.go(EXPORT)
    def give(self,paths):
        if self.core.busy() or self.core.auto:self.note.say('Wait until this is done, then add your videos.');return
        self.player.stop();self.current=None
        if self.core.give(paths):self.go(HOME);self.folder_text.setText(str(self.core.folder))
        else:self.go(HOME);self.show_home('There are no videos in there. It takes MP4, MKV, MOV, AVI and most other video files.')
    def choose_folder(self):
        path=QFileDialog.getExistingDirectory(self,'Choose the folder your videos are in',str(self.core.folder if self.core.has_videos() else Path.home()/'Videos'))
        if path:self.give([path])
    def choose_files(self):
        paths,_=QFileDialog.getOpenFileNames(self,'Choose your videos',str(self.core.folder if self.core.has_videos() else Path.home()/'Videos'),'Videos ('+KINDS+')')
        if paths:self.give(paths)
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls():event.acceptProposedAction();self.drop.hover(True)
    def dragLeaveEvent(self,event):self.drop.hover(False)
    def dropEvent(self,event):self.drop.hover(False);event.acceptProposedAction();paths=[u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()];QTimer.singleShot(0,lambda:self.give(paths))

    # ----- pick clips -----
    def pick_page(self):
        page=QWidget();self.show_group=QButtonGroup(self);shows=rows(spacing=2)
        for n,name in enumerate(['Best','All','Picked']):b=button(name);b.setProperty('pick',True);b.setCheckable(True);self.show_group.addButton(b,n);shows.addWidget(b)
        self.show_group.button(0).setChecked(True);self.show_group.idClicked.connect(self.refilter);self.days=QComboBox();self.days.setAccessibleName('Day');self.days.setMaxVisibleItems(16);self.days.currentIndexChanged.connect(self.refilter);self.hits=QComboBox();self.hits.setAccessibleName('Damage')
        for text,low in (('Any damage',0),('100+ damage',100),('150+ damage',150),('200+ damage',200),('250+ damage',250)):self.hits.addItem(text,low)
        self.hits.currentIndexChanged.connect(self.refilter)
        for w in (self.days,self.hits):w.setMinimumWidth(138);w.wheelEvent=lambda e:e.ignore()
        self.undo_button=button('Undo',self.undo);self.redo_button=button('Redo',self.redo);self.clear_button=button('Unpick all',self.core.clear,flat=True);self.best_button=button('Pick the best for me',self.pick_best)
        self.wall=Wall(self.pictures);self.wall.pick.connect(self.toggle);self.wall.watch.connect(self.watch);self.wall.show_only.connect(lambda key:self.watch(key,False));self.wall.play.connect(self.play)
        self.player=Player(self.core.prefs.get('muted',False));self.player.trimmed.connect(lambda a,b:self.current and self.core.trim(self.current,a,b));self.player.ended.connect(self.play_look);self.title=label('',18,True,head=True);self.facts=label('',13,soft=True,wrap=True)
        self.play_button=button('Play',self.play);self.sound=button('',self.mute);self.untrim=button('Reset length',lambda:self.core.untrim(self.current),flat=True);self.add_button=button('Add to video',lambda:self.toggle(self.current));self.use_moment=button('Make a clip here',self.use);self.mark=button('Mark kill icon',self.grab_frame)
        for w in (self.add_button,self.use_moment):w.setProperty('add',True)
        for w in (self.play_button,self.sound):w.setMinimumWidth(92)
        side=QWidget();side.setFixedWidth(400);side.setLayout(rows(self.player,rows(self.title,self.facts,vertical=True,spacing=2),rows(self.play_button,self.sound,None,self.untrim,self.mark,spacing=8),self.add_button,self.use_moment,vertical=True,spacing=10));side.layout().addStretch(1);self.sound_look()
        bar=QWidget();bar.setObjectName('bottom');bar.setStyleSheet(f'QWidget#bottom{{background:{PANEL};}}');self.progress=Bar();self.state=label('',17,True,head=True);self.detail=label('',13,soft=True);self.stop_button=button('Stop',self.core.stop);self.export_button=button('Export',lambda:self.open_export(),main=True);self.export_button.setMinimumWidth(200)
        bar.setLayout(rows(self.progress,rows(rows(self.state,self.detail,vertical=True,spacing=1),None,self.stop_button,self.best_button,self.export_button,spacing=12,margins=(28,12,28,14)),vertical=True,spacing=0));inner=QWidget();inner.setLayout(rows(rows(shows,self.days,self.hits,self.clear_button,None,self.find_button,self.undo_button,self.redo_button,spacing=8),rows(self.wall,side,spacing=20),vertical=True,spacing=10,margins=(28,16,28,10)));inner.layout().setStretch(1,1);page.setLayout(rows(inner,bar,vertical=True,spacing=0));page.layout().setStretch(0,1);self.look_at_clip();return page
    def refilter(self,*_):self.held={c['id'] for c in self.core.clips if c['picked']};self.show_clips();self.wall.verticalScrollBar().setValue(0)
    def fill_days(self):
        """The days with kills, newest first, for what is being shown."""
        counts={}
        for c in self.group():
            if c['day']:counts[c['day']]=counts.get(c['day'],0)+1
        wanted=self.days.currentData();items=[('Any day',None)]+[(f'{day_name(d)}  ({n})',d) for d,n in sorted(counts.items(),reverse=True)]
        if wanted and wanted not in counts:items.append((f'{day_name(wanted)}  (0)',wanted))
        if items==getattr(self,'day_items',None):return
        self.day_items=items;self.days.blockSignals(True);self.days.clear();[self.days.addItem(t,d) for t,d in items];self.days.setCurrentIndex(max(0,self.days.findData(wanted) if wanted else 0));self.days.blockSignals(False)
    def group(self):which=self.show_group.checkedId();return [c for c in self.core.clips if which==1 or ((c['picked'] or c['id'] in getattr(self,'held',())) if which==2 else c.get('best') or c.get('manual'))]
    def visible(self):
        day,low=self.days.currentData(),self.hits.currentData() or 0;items=[c for c in self.group() if (not day or c['day']==day) and (c['damage'] or 0)>=low]
        return sorted(items,key=lambda c:-c.get('score',0)) if self.show_group.checkedId()==0 else sorted(items,key=lambda c:-c.get('clock',0))
    def show_clips(self):
        self.fill_days();items=self.visible();picked=self.core.picked();self.wall.some=bool(picked);self.wall.model().show(items);self.show_group.button(2).setText(f'Picked ({len(picked)})');self.clear_button.setVisible(bool(picked));self.best_button.setEnabled(bool(self.core.clips));clip=self.core.find(self.current) if self.current else None
        for b,steps,word in ((self.undo_button,self.core.past,'Undo'),(self.redo_button,self.core.future,'Redo')):b.setEnabled(bool(steps));b.setToolTip(f'{word} {steps[-1][0]}' if steps else f'Nothing to {word.lower()}')
        filtered=self.days.currentData() or self.hits.currentData();self.wall.empty=(('No clips match. Try Any day or Any damage.' if filtered else 'Nothing picked yet.' if self.show_group.checkedId()==2 else 'No best kills found. Press All to see every kill.') if self.core.clips else 'Looking through your recordings. Your kills will show up here.' if self.core.doing else 'Press "Find new kills" to look through your videos.')
        if not items:self.wall.viewport().update()
        if clip:self.player.refresh(clip)
        elif items and not self.free and self.isVisible():self.watch(items[0]['id'],False)
        self.look_at_clip();self.look_at_picks()
    def undo(self):self.stepped('Undid',self.core.undo())
    def redo(self):self.stepped('Redid',self.core.redo())
    def stepped(self,word,what):
        if what:self.note.say(f'{word} {what}.')
    def look_at_picks(self):
        picked=self.core.picked();n=len(picked);busy=self.core.doing is not None
        if not busy and not self.core.trouble:self.state.setText(f'{many(n)} picked' if n else 'Click the clips you want');self.detail.setText(f'About {clock(sum(c["length"] for c in picked))} long. Click a clip to take it out or put it back.' if n else 'Click a clip to put it in your video.');self.detail.setVisible(True)
        self.export_button.setText(f'Export {many(n)}' if n else 'Export');self.export_button.setEnabled(bool(n) and not busy)
    def watch(self,key,play=True):
        clip=self.core.find(key)
        if not clip:return
        self.free=None;self.current=key;self.wall.show_watching(key);self.player.show_clip(clip,play);self.look_at_clip();QTimer.singleShot(60,self.play_look)
    def toggle(self,key):
        if key:self.core.toggle(key)
    def look_at_clip(self):
        clip=self.core.find(self.current) if self.current else None;has=bool(clip or self.free)
        for w in (self.play_button,self.sound):w.setEnabled(has)
        self.add_button.setVisible(not self.free);self.add_button.setEnabled(bool(clip));self.use_moment.setVisible(bool(self.free));self.mark.setVisible(bool(self.free) and self.core.game!='apex');self.untrim.setVisible(bool(clip and clip['trimmed']));on=bool(clip and clip['picked'])
        if self.add_button.property('in')!=on or not self.add_button.text():self.add_button.setProperty('in',on);self.add_button.style().unpolish(self.add_button);self.add_button.style().polish(self.add_button)
        self.add_button.setText('Take out of video' if on else 'Add to video')
        if clip:self.title.setText(f'{clip["damage"]} damage' if clip['damage'] else 'Clip');self.facts.setText(f'{clip["when"]}, {clip["length"]:.1f} seconds')
        elif self.free:self.title.setText('Find your moment');self.facts.setText('Click the bar to move through the recording, then press Make a clip here.')
        else:self.title.setText('');self.facts.setText('')
    def play(self):self.player.toggle();QTimer.singleShot(60,self.play_look)
    def play_look(self):self.play_button.setText('Pause' if self.player.playing() else 'Play')
    def mute(self):now=not self.player.audio.isMuted();self.player.audio.setMuted(now);self.core.save_prefs(muted=now);self.sound_look()
    def sound_look(self):self.sound.setText('Sound: off' if self.player.audio.isMuted() else 'Sound: on')
    def pick_best(self):n=self.core.pick_best();self.note.say(f'Picked your {many(n,"best kill")}. Press Undo to go back.')
    def find_kills(self):self.core.find_kills()
    def show_status(self,s):
        find=s['kind']=='find';self.progress.set(s['part'] if find else None);self.stop_button.setVisible(find);self.find_button.setEnabled(not s['busy'])
        if find or s['kind']=='error':self.state.setText(s['title']);self.detail.setText(s['detail']);self.detail.setVisible(bool(s['detail']))
        if s['kind']=='error' and self.pages.currentIndex()==HOME:self.show_home(s['detail'])
        if s['kind']=='export':self.work_bar.set(s['part']);self.work_part.setText(f'{int(s["part"]*100)}%');self.work_text.setText(s['detail'])
        self.look_at_picks()
        if not self.core.clips:self.show_clips()
    def open_recording(self):
        path,_=QFileDialog.getOpenFileName(self,'Open a recording',str(self.core.folder),'Videos ('+KINDS+');;All files (*.*)')
        if not path:return
        import media
        try:length=media.probe(path)['duration']
        except Exception:self.note.say('That file could not be opened as a video.');return
        self.current=None;self.wall.show_watching(None);self.free={'file':path,'in':0,'out':length,'source_duration':length,'events':[],'id':'free'};self.go(PICK);self.player.show_clip(self.free,False);self.look_at_clip()
    def use(self):key=self.core.add_manual(self.free['file'],self.player.media.position()/1000,self.free['source_duration']);self.free=None;self.watch(key,False);self.note.say('Clip added to your video.')
    def grab_frame(self):
        clip=self.free;at=self.player.media.position()/1000
        def work():
            import media
            try:self.frame_ready.emit(media.frame(clip['file'],at,1280),'')
            except Exception as error:self.frame_ready.emit(None,str(error))
        threading.Thread(target=work,daemon=True).start()
    def mark_frame(self,image,error):
        if image is None:self.note.say('That frame could not be read. Move a little and try again.');return
        if MarkIcon(self,image,self.core.game).exec():self.note.say('Saved. Now press Find new kills.')

    # ----- export -----
    def export_page(self):
        c=self.core;self.export_title=label('',26,True,head=True);want=c.prefs.get('outputs',['video','tiktok']);self.choices={}
        grid=QGridLayout();grid.setSpacing(12)
        for n,(key,title,detail) in enumerate([('video','YouTube video','Widescreen, 1440p, ready to upload'),('tiktok','TikTok video','Vertical, ready to upload'),('capcut','CapCut project','Open it in CapCut and keep editing'),('resolve','DaVinci Resolve timeline','Open it in Resolve and keep editing')]):
            w=Choice(title,detail,key in want);w.toggled.connect(self.look_at_export);self.choices[key]=w;grid.addWidget(w,n//2,n%2)
        self.song=label('',17,True,head=True);self.song.setWordWrap(True);self.no_song=button('No music',self.remove_song,flat=True);song=rows(self.song,self.no_song,button('Change song',self.choose_song));song.setStretch(0,1);self.logo_on=QCheckBox('Put my logo in the video');self.logo_on.setChecked(c.prefs.get('logo_on',True));self.logo_on.toggled.connect(lambda v:c.save_prefs(logo_on=v));self.start=button('Export',self.start_export,main=True);self.start.setMinimumWidth(240);self.problem=label('',14,wrap=True);self.problem.setStyleSheet(f'font-size:14px;color:{KNOCK};')
        options=rows(self.export_title,label('What do you want?',18,True,head=True),grid,label('Song',18,True,head=True),song,self.logo_on,self.problem,rows(button('Back to clips',lambda:self.go(PICK)),None,self.start),vertical=True,spacing=14);options.insertSpacing(1,10);options.insertSpacing(4,14);options.insertSpacing(9,12);options.addStretch(1)
        self.work_part=label('0%',64,True,head=True);self.work_text=label('',15,soft=True);self.work_bar=Bar();self.work_bar.setFixedHeight(8);work=rows(label('Making your video',26,True,head=True),self.work_part,self.work_bar,self.work_text,rows(button('Stop',c.stop),None),vertical=True,spacing=16);work.addStretch(1)
        self.done_title=label('Your video is ready',26,True,head=True);self.done_facts=label('',15,soft=True,wrap=True);self.cover=QLabel();self.done_buttons=QVBoxLayout();self.done_buttons.setSpacing(10);done=rows(self.done_title,self.done_facts,self.cover,self.done_buttons,rows(button('Change the clips',self.change_clips),button('Make another',lambda:self.finish(HOME)),None,spacing=10),vertical=True,spacing=16);done.addStretch(1)
        self.steps=QStackedWidget()
        for box in (options,work,done):self.steps.addWidget(scrolling(box,720,True))
        return self.steps
    def open_export(self,problem=''):
        n=len(self.core.picked());self.export_title.setText(f'Export {many(n)}');longest=self.core.style['tiktok_seconds'];total=sum(c['length'] for c in self.core.picked());self.choices['tiktok'].tell('Vertical, ready to upload' if total+5<longest else f'Vertical, your best {longest:.0f} seconds');self.problem.setText(problem);self.problem.setVisible(bool(problem));self.look_at_export();self.steps.setCurrentIndex(0);self.go(EXPORT)
    def look_at_export(self,*_):self.start.setEnabled(any(w.isChecked() for w in self.choices.values()))
    def start_export(self):
        wanted=[k for k,w in self.choices.items() if w.isChecked()];self.core.save_prefs(outputs=wanted);style={} if self.logo_on.isChecked() else {'logo_after_clips':0}
        self.from_home=False
        for k,w in self.makes.items():w.blockSignals(True);w.setChecked(k in wanted);w.blockSignals(False)
        if self.core.export(wanted,style):self.working()
        else:self.open_export('Your videos are still being checked. Try again when that is done.')
    def export_failed(self,text):
        self.steps.setCurrentIndex(0)
        if getattr(self,'from_home',True):self.go(HOME);self.show_home(text)
        else:self.open_export(text)
    def export_done(self,result):
        self.result=result;self.done_facts.setText(f'{many(result["clips"])}, {clock(result["seconds"])} long. Saved in {result["folder"]}')
        while self.done_buttons.count():old=self.done_buttons.takeAt(0).layout();self.empty(old);old.deleteLater()
        self.done_buttons.addLayout(rows(*self.actions(result,True),None,spacing=10));shown=QPixmap(str(Path(result['folder'])/'cover.jpg'));self.cover.setVisible(not shown.isNull())
        if not shown.isNull():ratio=self.devicePixelRatioF();shown=shown.scaledToWidth(round(560*ratio),Qt.TransformationMode.SmoothTransformation);shown.setDevicePixelRatio(ratio);self.cover.setPixmap(shown)
        self.done_title.setText('Your video is ready' if result.get('video') or result.get('tiktok') else 'Your project is ready');self.steps.setCurrentIndex(2);self.go(EXPORT)
    @staticmethod
    def empty(box):
        while box.count():
            w=box.takeAt(0).widget()
            if w:w.hide();w.deleteLater()
    def change_clips(self):
        """Shows just the clips that were used, so a few can be dropped."""
        self.finish(PICK);self.days.setCurrentIndex(0);self.hits.setCurrentIndex(0);self.show_group.button(2).setChecked(True);self.refilter()
    def finish(self,page):self.steps.setCurrentIndex(0);self.go(page)
    def actions(self,e,first=False):
        """The same plain buttons everywhere a finished export is shown."""
        def there(p):return bool(p) and Path(p).exists()
        found=[]
        if there(e.get('video')):found.append(('Watch video',lambda p=e['video']:self.open(p)))
        if there(e.get('tiktok')):found.append(('Watch TikTok',lambda p=e['tiktok']:self.open(p)))
        ready=[p for p in e.get('capcut') or [] if Path(p).is_dir()]
        if ready:found.append(('Open in CapCut',lambda p=ready:self.open_capcut(p)))
        if there(e.get('timeline')):found.append(('Use in Resolve',lambda p=e['timeline']:self.copy(p)))
        return [button(t,a,main=first and n==0) for n,(t,a) in enumerate(found)]+[button('Open folder',lambda p=e['folder']:self.open(p),flat=True)]
    def show_song(self):
        names=[Path(x).stem for x in self.core.songs()]
        for text,none in ((self.song,self.no_song),(self.home_song,self.home_no_song)):text.setText(', then '.join(names) if names else 'No music');none.setVisible(bool(names))
    def remove_song(self):self.core.set_style(songs=[]);self.show_song()
    def choose_song(self):
        first=next(iter(self.core.songs()),'');paths,_=QFileDialog.getOpenFileNames(self,'Choose your song',str(Path(first).parent if first else Path.home()/'Music'),'Music (*.mp3 *.wav *.m4a *.flac *.ogg);;All files (*.*)')
        if paths:self.core.set_style(songs=paths);self.show_song()

    # ----- my exports -----
    def exports_page(self):self.export_list=rows(vertical=True,spacing=12);return scrolling(self.export_list,980)
    def fill_exports(self):
        while self.export_list.count():
            w=self.export_list.takeAt(0).widget()
            if w:w.hide();w.deleteLater()
        found=self.core.finished_edits();self.export_list.addWidget(label('My videos',22,True,head=True))
        if not found:self.export_list.addWidget(label('Nothing here yet. Press Edit and your video shows up here.',14,soft=True,wrap=True))
        for e in found:self.export_list.addWidget(self.line(e))
        self.export_list.addStretch(1)
    def line(self,e):
        w=QFrame();w.setObjectName('line');w.setStyleSheet(f'QFrame#line{{background:{PANEL};border-radius:12px;}}');words=rows(label(e.get('name') or Path(e['folder']).name,17,True,head=True),label(f'{datetime.fromtimestamp(e["when"]):%b %d, %I:%M %p}, {many(e["clips"])}, {clock(e["seconds"])} long',13,soft=True),vertical=True,spacing=2);right=rows(words,rows(*self.actions(e),None,spacing=8),vertical=True,spacing=12);right.insertStretch(0,1);right.addStretch(1);line=rows(spacing=18,margins=(12,12,16,12));shown=QPixmap(str(Path(e['folder'])/'cover.jpg'))
        if not shown.isNull():ratio=self.devicePixelRatioF();shown=shown.scaled(round(224*ratio),round(126*ratio),Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation);shown.setDevicePixelRatio(ratio);picture=QLabel();picture.setPixmap(shown);picture.setFixedSize(224,126);line.addWidget(picture)
        line.addLayout(right,1);w.setLayout(line);return w
    def open(self,path):
        if Path(path).exists():os.startfile(str(path))
        else:self.note.say('That file was moved or deleted.')
    def copy(self,path):QGuiApplication.clipboard().setText(str(path));self.note.say('Copied. In Resolve, open File, Import, Timeline, then paste it as the file name.')
    def open_capcut(self,folders):
        try:new=self.core.send_to_capcut(folders)
        except OSError as error:self.note.say(f'CapCut could not get the project: {error.strerror or error}');return
        if new is None:self.note.say('CapCut was not found on this PC. Install it and open it once, then press this again.');return
        opened=capcut_draft.launch();self.note.say(('Added to CapCut. ' if new else 'Already in CapCut. ')+('Look for it in your projects.' if opened else 'Open CapCut and look in your projects.')+(' If CapCut was open, close and reopen it.' if new else ''))

    # ----- settings -----
    def settings_page(self):
        c=self.core;s=c.style;box=rows(vertical=True,spacing=8);self.saver=QTimer(self,singleShot=True,interval=400);self.changed={};self.saver.timeout.connect(self.save_style)
        def section(text,space=22):
            if box.count():box.addSpacing(space)
            box.addWidget(label(text,22,True,head=True))
        def field(title,w,help=''):
            text=rows(label(title,14),*([label(help,13,soft=True,wrap=True)] if help else []),vertical=True,spacing=2);line=rows(text,w,spacing=20,margins=(0,6,0,6));line.setStretch(0,1);box.addLayout(line)
        def later(**values):self.changed.update(values);self.saver.start()
        section('Your videos');self.folder_text=label(str(c.folder),14,soft=True,wrap=True);line=rows(self.folder_text,button('Change folder',self.choose_folder));line.setStretch(0,1);box.addLayout(line);name=QLineEdit(c.name);name.setMinimumWidth(250);name.editingFinished.connect(lambda:c.save_prefs(name=name.text().strip() or 'My Edit'));field('Name for your videos',name)
        section('How each clip is cut');self.picture=Timing();self.picture.set(s['before_first_bullet'],s['after_knock']);box.addWidget(self.picture);grid=QGridLayout();grid.setHorizontalSpacing(36);self.controls={}
        for n,(key,title,low,high,step,unit,digits) in enumerate([('before_first_bullet','Before your first bullet',.05,.5,.05,'s',2),('after_knock','After the knock',.1,1,.05,'s',2),('gun_volume_db','Gun sound',-20,20,1,' dB',0),('tiktok_seconds','Longest TikTok',15,180,1,'s',0)]):
            w=SliderRow(title,low,high,step,s[key],unit,digits);self.controls[key]=w;grid.addWidget(w,n//2,n%2)
            w.changed.connect(lambda v,key=key,digits=digits:(later(**{key:v if digits else int(v)}),self.picture.set(self.controls['before_first_bullet'].value(),self.controls['after_knock'].value())))
        box.addLayout(grid);section('What counts as a best kill');box.addWidget(label('Used by "Pick the best for me".',13,soft=True));grid=QGridLayout();grid.setHorizontalSpacing(36)
        for n,(key,title,low,high,step,unit,digits) in enumerate([('minimum_damage','Lowest damage',0,300,5,'',0),('max_kill_seconds','Slowest kill',1,8,.25,'s',2)]):
            w=SliderRow(title,low,high,step,s[key],unit,digits);self.controls[key]=w;w.changed.connect(lambda v,key=key,digits=digits:later(**{key:v if digits else int(v)}));grid.addWidget(w,0,n)
        box.addLayout(grid);section('Look')
        for key,title in [('blur_names','Blur my name and the kill feed'),('color_look','Titan colours'),('end_logo','Show my logo again at the end')]:w=QCheckBox(title);w.setChecked(bool(s[key]));w.toggled.connect(lambda v,key=key:c.set_style(**{key:v}));box.addWidget(w)
        after=SliderRow('Clips before my logo',1,10,1,max(1,s['logo_after_clips']),'',0);after.changed.connect(lambda v:later(logo_after_clips=int(v)));after.setMaximumWidth(410);box.addWidget(after);self.logo_name=label('',13,soft=True);box.addLayout(rows(button('Change logo',self.choose_logo),button('Use my two_derr logo',lambda:(c.set_style(logo=''),self.show_logo()),flat=True),self.logo_name,None));self.show_logo()
        section('More');speed=QComboBox();speed.addItems(SPEEDS);speed.setCurrentText(c.prefs.get('speed','Fast'));speed.currentTextChanged.connect(lambda v:c.save_prefs(speed=v));field('Search speed',speed,'Use Low load if you are playing.');game=QComboBox();game.addItems(list(GAMES.values()));game.setCurrentText(GAMES[c.game]);game.currentTextChanged.connect(self.choose_game);field('Game',game,'For other games you show the app your kill icon once.')
        for w in (speed,game):w.setMinimumWidth(250);w.wheelEvent=lambda e:e.ignore()
        for key,title in [('all_files','Use every video in the folder, even other games and finished edits')]:w=QCheckBox(title);w.setChecked(bool(c.config[key]));w.toggled.connect(lambda v,key=key:c.set_config(**{key:v}));box.addWidget(w)
        cpu=QCheckBox('Search without the graphics card');cpu.setChecked(c.config.get('decoder')=='cpu');cpu.toggled.connect(lambda v:c.set_config(decoder='cpu' if v else 'auto'));box.addWidget(cpu)
        def place(title,action,text):self_text=label('',13,soft=True,wrap=True);w=button(text,action);words=rows(label(title,14),self_text,vertical=True,spacing=2);line=rows(words,w,spacing=20,margins=(0,6,0,6));line.setStretch(0,1);box.addLayout(line);return self_text
        self.where=place('Where videos are saved',self.choose_output,'Change');self.where.setText(str(style_config.output_folder(s)));self.capcut_where=place('CapCut projects folder',self.choose_capcut,'Change');self.show_capcut();place('Missed a kill?',self.open_recording,'Add a clip by hand').setText('Open a recording and choose the moment yourself.');place('Something wrong?',lambda:self.open(str(DATA/'edit.log')),'Open log').setText('The log says what the last export did.')
        box.addSpacing(10);box.addWidget(label(f'FPS Clipper Studio {VERSION}. Everything stays on this PC.',13,soft=True));box.addStretch(1);return scrolling(box,860)
    def save_style(self):changed,self.changed=self.changed,{};self.core.set_style(**changed)
    def choose_game(self,name):self.player.stop();self.current=None;self.core.set_game(next(k for k,v in GAMES.items() if v==name));self.look_at_clip()
    def show_logo(self):logo=self.core.style['logo'];self.logo_name.setText(Path(logo).name if logo else '')
    def choose_logo(self):
        path,_=QFileDialog.getOpenFileName(self,'Choose a logo video','','Video (*.mov *.mp4 *.webm);;All files (*.*)')
        if path:self.core.set_style(logo=path);self.show_logo()
    def choose_output(self):
        path=QFileDialog.getExistingDirectory(self,'Choose where videos are saved',str(Path.home()/'Videos'))
        if path:self.core.set_style(output=path);self.where.setText(path)
    def show_capcut(self):found=self.core.capcut_folder();self.capcut_where.setText(str(found) if found else 'CapCut was not found on this PC yet.')
    def choose_capcut(self):
        path=QFileDialog.getExistingDirectory(self,'Choose the CapCut projects folder',str(self.core.capcut_folder() or Path.home()))
        if path:self.core.save_prefs(capcut=path);self.show_capcut()

def guard(window):
    """A surprise is written down and shown. It never closes the app."""
    import traceback
    def caught(kind,error,trace):
        try:
            DATA.mkdir(exist_ok=True)
            with (DATA/'app.log').open('a',encoding='utf-8') as out:out.write(f'\n{datetime.now():%Y-%m-%d %H:%M:%S}\n'+''.join(traceback.format_exception(kind,error,trace)))
            window.note.say('Something went wrong, but nothing was lost. Try that again.')
        except Exception:pass
    sys.excepthook=caught
def main():
    try:ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('FPSClipper.Studio')
    except (AttributeError,OSError):pass
    app=QApplication(sys.argv);app.setApplicationName('FPS Clipper Studio');window=Window();guard(window);window.show();dropped=[a for a in sys.argv[1:] if Path(a).exists()]
    if dropped:window.give(dropped)   # videos dropped on the app's icon
    sys.exit(app.exec())
if __name__=='__main__':main()
