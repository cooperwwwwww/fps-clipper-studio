"""CapCut projects: one folder per project that CapCut for Windows opens like any other draft.

CapCut has no timeline import, so the project itself is written. Times are whole microseconds, and
every clip starts exactly where the one before it ends. Nothing in CapCut's own files is changed:
sending a project only adds a new folder next to the existing ones.
"""
import json,os,re,shutil,subprocess,time,uuid
from pathlib import Path

CONTENT='draft_content.json';META='draft_meta_info.json'
PLATFORM={'app_id':359289,'app_source':'cc','app_version':'6.7.0','os':'windows'}
MATERIALS=('ai_translates audio_balances audio_effects audio_fades audio_track_indexes audios beats canvases chromas color_curves common_mask digital_human_model_dressing digital_humans drafts effects flowers green_screens handwrites hsl images '
 'log_color_wheels loudnesses manual_beautys manual_deformations material_animations material_colors multi_language_refs placeholder_infos placeholders plugin_effects primary_color_wheels realtime_denoises shapes smart_crops smart_relights '
 'sound_channel_mappings speeds stickers tail_leaders text_templates texts time_marks transitions video_effects video_trackings videos vocal_beautifys vocal_separations').split()

def key():return uuid.uuid4().hex
def upper():return str(uuid.uuid4()).upper()
def micro(seconds):return int(round(seconds*1_000_000))
def span(start,end):return {'start':micro(start),'duration':micro(end)-micro(start)}
def loudness(db):return round(10**(db/20),6)

class Draft:
    def __init__(self,name,width,height,fps):
        self.name=name;self.size=(width,height);self.fps=fps;self.materials={k:[] for k in MATERIALS};self.video=[];self.audio=[];self.known={}
    def _media(self,kind,path,seconds,width=0,height=0):
        """One library entry per file, however many clips use it."""
        path=str(Path(path).resolve()).replace('\\','/')
        if (kind,path) in self.known:return self.known[kind,path]
        ident=key();name=Path(path).name;length=micro(seconds)
        if kind=='videos':
            corners={f'{side}_{axis}':float(value) for side,x,y in (('upper_left',0,0),('upper_right',1,0),('lower_left',0,1),('lower_right',1,1)) for axis,value in (('x',x),('y',y))}
            entry={'id':ident,'local_material_id':'','material_id':ident,'material_name':name,'path':path,'media_path':'','type':'video','duration':length,'width':width,'height':height,'category_id':'','category_name':'local','check_flag':63487,'crop':corners,'crop_ratio':'free','crop_scale':1.0,'audio_fade':None}
        else:entry={'id':ident,'local_material_id':ident,'music_id':ident,'name':name,'path':path,'type':'extract_music','duration':length,'app_id':0,'category_id':'','category_name':'local','check_flag':3,'copyright_limit_type':'none','effect_id':'','formula_id':'','source_platform':0,'wave_points':[]}
        self.materials[kind].append(entry);self.known[kind,path]=ident;return ident
    def _segment(self,material,at,source,volume,fade=None):
        speed=key();self.materials['speeds'].append({'id':speed,'type':'speed','mode':0,'speed':1.0,'curve_speed':None});refs=[speed]
        if fade:ident=key();self.materials['audio_fades'].append({'id':ident,'type':'audio_fade','fade_type':0,'fade_in_duration':micro(fade[0]),'fade_out_duration':micro(fade[1])});refs.append(ident)
        return {'id':key(),'material_id':material,'target_timerange':at,'source_timerange':source,'speed':1.0,'volume':volume,'last_nonzero_volume':volume or 1.0,'extra_material_refs':refs,'visible':True,'reverse':False,'render_index':0,'track_render_index':0,'track_attribute':0,'common_keyframes':[],'keyframe_refs':[],
                'enable_adjust':True,'enable_lut':True,'enable_color_curves':True,'enable_color_wheels':True,'enable_color_correct_adjust':False,'enable_color_match_adjust':False,'enable_smart_color_adjust':False}
    def add_video(self,path,at,end,source,length,width,height,volume=1.0,fill=False,zoom=1.0):
        """Puts source seconds of a file at [at,end). fill zooms it so it covers the whole canvas."""
        if fill:
            w,h=self.size;fit=min(w/width,h/height);zoom=round(max(w/width,h/height)/fit,6)
        when=span(at,end);segment=self._segment(self._media('videos',path,length,width,height),when,{'start':micro(source),'duration':when['duration']},volume)
        segment.update(clip={'alpha':1.0,'rotation':0.0,'flip':{'horizontal':False,'vertical':False},'scale':{'x':zoom,'y':zoom},'transform':{'x':0.0,'y':0.0}},uniform_scale={'on':True,'value':1.0},hdr_settings={'intensity':1.0,'mode':1,'nits':1000});self.video.append(segment)
    def add_music(self,path,at,end,source,length,db,fade=(.05,1.5)):
        end=min(end,at+length-source);when=span(at,end);segment=self._segment(self._media('audios',path,length),when,{'start':micro(source),'duration':when['duration']},loudness(db),fade);segment.update(clip=None,hdr_settings=None);self.audio.append(segment)
    def content(self):
        ends=[s['target_timerange']['start']+s['target_timerange']['duration'] for s in self.video+self.audio]
        def track(kind,segments):return {'id':key(),'type':kind,'attribute':0,'flag':0,'is_default_name':True,'name':'','segments':segments}
        settings={'maintrack_adsorb':True,'video_mute':False,'material_save_mode':0,'export_range':None,'zoom_info_params':None,'use_float_render':False,'subtitle_sync':True,'lyrics_sync':True,'lyrics_recognition_id':'','subtitle_recognition_id':'','subtitle_keywords_config':None,
                  'attachment_info':[],'system_font_list':[],'multi_language_list':[],'subtitle_taskinfo':[],'lyrics_taskinfo':[],'multi_language_main':'none','multi_language_current':'none','multi_language_mode':'none',
                  **{f'{k}_index':1 for k in ('adjust_max','combination_max','sticker_max','extract_audio_last','original_sound_last','record_audio_last')}}
        return {'id':upper(),'name':self.name,'path':'','version':360000,'new_version':'140.0.0','platform':PLATFORM,'last_modified_platform':PLATFORM,'fps':float(self.fps),'duration':max(ends,default=0),'canvas_config':{'width':self.size[0],'height':self.size[1],'ratio':'original','background':None},
                'color_space':0,'config':settings,'materials':self.materials,'tracks':[track('video',self.video)]+([track('audio',self.audio)] if self.audio else []),'keyframes':{k:[] for k in ('adjusts','audios','effects','filters','handwrites','stickers','texts','videos')},'keyframe_graph_list':[],'relationships':[],'lyrics_effects':[],
                'cover':None,'retouch_cover':None,'static_cover_image_path':'','extra_info':None,'group_container':None,'mutable_config':None,'time_marks':None,'source':'default','create_time':0,'update_time':0,'is_drop_frame_timecode':False,'free_render_index_mode_on':False,'render_index_track_mode_on':False}
    def save(self,folder,cover=None):
        folder=Path(folder);folder.mkdir(parents=True);content=self.content()
        (folder/CONTENT).write_text(json.dumps(content,ensure_ascii=False),encoding='utf-8')
        if cover:
            try:shutil.copy2(cover,folder/'draft_cover.jpg')
            except OSError:pass
        (folder/META).write_text(json.dumps(self.meta(folder,content),ensure_ascii=False),encoding='utf-8');return folder
    def meta(self,folder,content):
        now=int(time.time()*1_000_000);library=[]
        for kind,items in (('video',content['materials']['videos']),('music',content['materials']['audios'])):
            for m in items:library.append({'id':upper(),'metetype':kind,'type':0,'file_Path':m['path'],'extra_info':Path(m['path']).name,'duration':m['duration'],'width':m.get('width',0),'height':m.get('height',0),'create_time':now//1_000_000,'import_time':now//1_000_000,'import_time_ms':now,'item_source':1,'md5':'','roughcut_time_range':{'start':0,'duration':m['duration']},'sub_time_range':{'start':-1,'duration':-1}})
        return {'draft_id':upper(),'draft_name':self.name,'draft_fold_path':Path(folder).as_posix(),'draft_root_path':Path(folder).parent.as_posix(),'draft_cover':'draft_cover.jpg' if (Path(folder)/'draft_cover.jpg').exists() else '','tm_draft_create':now,'tm_draft_modified':now,'tm_draft_removed':0,'tm_duration':content['duration'],
                'draft_materials':[{'type':0,'value':library}]+[{'type':n,'value':[]} for n in (1,2,3,6,7,8)],'draft_materials_copied_info':[],'draft_segment_extra_info':[],'draft_timeline_materials_size_':(Path(folder)/CONTENT).stat().st_size,'draft_new_version':'','draft_type':'','draft_removable_storage_device':'','draft_deeplink_url':'',
                **{k:'' for k in ('cloud_package_completed_time','draft_cloud_capcut_purchase_info','draft_cloud_package_type','draft_cloud_purchase_info','draft_cloud_template_id','draft_cloud_tutorial_info','draft_cloud_videocut_purchase_info','tm_draft_cloud_completed')},'draft_cloud_last_action_download':False,'tm_draft_cloud_entry_id':0,'tm_draft_cloud_modified':0,
                'draft_is_invisible':False,'draft_is_ai_shorts':False,'draft_is_ai_translate':False,'draft_is_ai_packaging_used':False,'draft_is_ae_produce':False,'draft_is_article_video_draft':False,'draft_is_from_deeplink':'false','draft_is_cloud_temp_draft':False,'cloud_draft_cover':False,'cloud_draft_sync':False,
                'draft_enterprise_info':{'draft_enterprise_extra':'','draft_enterprise_id':'','draft_enterprise_name':'','enterprise_material':[]}}

# ---------- from the app's own plans ----------
def from_edit(plan,logo,folder,name,clips=None,cover=None):
    """plan is an arranged edit. A vertical cut passes the full edit's clips, which hold the finished media."""
    tall=clips is not None;draft=Draft(name,*((1080,1920) if tall else (2560,1440)),60);second=lambda n:n/60;logo_at=[plan['logo_at']] if plan['logo_at'] is not None else []
    if plan.get('ending') is not None:logo_at.append(plan['ending'])
    items=[(c['at'],'clip',c) for c in plan['clips']]+[(at,'logo',None) for at in logo_at]
    for at,kind,c in sorted(items,key=lambda i:i[0]):
        if kind=='logo':size=plan['logo_frames'];draft.add_video(logo,second(at),second(at+size),0,second(size),2560,1440,zoom=1.155 if tall else 1.0);continue
        media,start,length=(c['media'],c['start'],c['length']) if not tall else (None,0,0)
        if tall:
            home=next(m for m in clips if m['file']==c['file'] and abs((m['source']+m['lead']/60)-(c['source']+c['lead']/60))<.02);media,length=home['media'],home['length'];start=max(0,min(length-c['frames'],home['start']+round((c['source']-home['source'])*60)))
        draft.add_video(media,second(at),second(at+c['frames']),second(start),second(length),2560,1440,fill=tall)
    for n,m in enumerate(plan['music']):
        stop=plan['music'][n+1]['at'] if n+1<len(plan['music']) else plan['frames'];draft.add_music(m['path'],second(m['at']),second(stop),m['start'],m['duration'],m['gain'],(.35 if m['start']>.1 else .02,2.5 if n+1==len(plan['music']) else .4))
    return draft.save(Path(folder)/safe(name),cover)
def from_segments(plan,infos,folder,name):
    """The plain clip list from Export timeline, cut straight from the recordings."""
    size=plan['settings'];draft=Draft(name,size['width'],size['height'],size['fps']);at=0
    for s in plan['segments']:
        info=infos[s['file']];frames=max(1,round((s['out']-s['in'])*size['fps']));end=at+frames;draft.add_video(s['file'],at/size['fps'],end/size['fps'],s['in'],info['duration'],info['width'],info['height'],fill=False);at=end
    return draft.save(Path(folder)/safe(name))
def safe(name):return re.sub(r'[<>:"/\\|?*\x00-\x1f]','',name).strip(' .')[:80] or 'FPS Clipper'

# ---------- CapCut on this PC ----------
def local():return Path(os.environ.get('LOCALAPPDATA',''))/'CapCut'
def projects(chosen=''):
    """Where CapCut keeps projects: picked by hand, moved in CapCut's settings, or the usual place."""
    if chosen and Path(chosen).is_dir():return Path(chosen)
    try:
        found=re.search(r'^currentCustomDraftPath\s*=\s*(.+)$',(local()/'User Data'/'Config'/'globalSetting').read_text(encoding='utf-8',errors='ignore'),re.M)
        if found and Path(found[1].strip()).is_dir():return Path(found[1].strip())
    except OSError:pass
    usual=local()/'User Data'/'Projects'/'com.lveditor.draft';return usual if usual.is_dir() else None
def program():
    apps=local()/'Apps'
    if not apps.is_dir():return None
    return next((p for p in [apps/'CapCut.exe',*sorted(apps.glob('*/CapCut.exe'),reverse=True)] if p.is_file()),None)
def send(folders,root):
    """Adds finished projects to CapCut. An existing project is never replaced."""
    sent=[]
    for folder in map(Path,folders):
        target=Path(root)/folder.name;n=2
        while target.exists():target=Path(root)/f'{folder.name} ({n})';n+=1
        shutil.copytree(folder,target);meta=json.loads((target/META).read_text(encoding='utf-8'));meta.update(draft_name=target.name,draft_fold_path=target.as_posix(),draft_root_path=target.parent.as_posix(),draft_id=upper());(target/META).write_text(json.dumps(meta,ensure_ascii=False),encoding='utf-8');sent.append(target)
    return sent
def launch():
    exe=program()
    if exe:subprocess.Popen([str(exe)],cwd=exe.parent,creationflags=getattr(subprocess,'DETACHED_PROCESS',0),close_fds=True)
    return bool(exe)
