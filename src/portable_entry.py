import multiprocessing
import sys

def main():
    multiprocessing.freeze_support()
    from runtime_paths import APP_ROOT
    if '--scan' in sys.argv:
        sys.argv.remove('--scan')
        (APP_ROOT/'data').mkdir(exist_ok=True)
        sys.stdout=sys.stderr=(APP_ROOT/'data'/'scanner.log').open('a',encoding='utf-8')
        import knock_cutter
        knock_cutter.main()
    elif '--auto-edit' in sys.argv:
        sys.argv.remove('--auto-edit')
        (APP_ROOT/'data').mkdir(exist_ok=True)
        sys.stdout=sys.stderr=(APP_ROOT/'data'/'edit.log').open('a',encoding='utf-8')
        import style_edit
        style_edit.main()
    elif '--self-test' in sys.argv:
        from pathlib import Path
        import json,tempfile
        from concurrent.futures import ProcessPoolExecutor
        import numpy as np
        from PIL import Image,ImageDraw,ImageFont
        import media,find_oneclips as detector
        import knock_cutter
        report={'passed':False}
        try:
            with tempfile.TemporaryDirectory(prefix='apex-portable-test-') as temporary:
                root=Path(temporary);video=root/'Apex portable test.mp4';cache=root/'cache';cache.mkdir()
                media.run(['-loglevel','error','-f','lavfi','-i','color=c=black:s=1280x720:r=60:d=2','-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-an','-n',str(video)])
                software_frames=sum(1 for _ in detector.raw_frames(video,None,(.15,.58,.7,.18),896,cuda=False))
                assert software_frames==120
                with ProcessPoolExecutor(max_workers=1,initializer=detector.init_worker) as pool:
                    record=pool.submit(detector.scan_clip,str(video),str(cache)).result(timeout=120)
                assert record['frames_checked']==record['expected_frames']==120
                detector.init_worker()
                card=Image.new('RGB',(650,160),'black');draw=ImageDraw.Draw(card)
                draw.text((20,20),'KNOCKED DOWN ENEMY',font=ImageFont.load_default(size=32),fill='white')
                draw.text((20,85),'120 DAMAGE INFLICTED',font=ImageFont.load_default(size=26),fill='white')
                rows,_=detector.OCR(np.array(card)[:,:,::-1].copy(),use_cls=False)
                assert detector.classify_banner(rows)['kind']=='knock'
                assert detector.damage_value(rows)==120
                record['events']=[dict(kind='knock',text='KNOCKED DOWN ENEMY',t=1,end=1,damage=120,damage_reads=[120,120])]
                plan,rows=knock_cutter.make_plan([record],root,pre=.5,post=.5)
                assert len(plan['segments'])==1
                media.write_fcpxml(plan,root/'timeline.fcpxml',{str(video):record['info']})
                (root/'plan.json').write_text(json.dumps(plan),encoding='utf-8')
                import apex_helper
                apex_helper.build(root/'plan.json',root/'timeline.lua')
                from export_store import publish,history
                options={'pre':.5,'post':.5,'minimum':100,'multi':'knock_or_kill'}
                first=publish([record],root/'Exports',options)
                before=Path(first['timeline']).read_bytes()
                second=publish([record],root/'Exports',options)
                assert first['timeline']!=second['timeline']
                assert Path(first['timeline']).read_bytes()==before
                assert len(history(root/'Exports'))==2
                report.update(passed=True,software_frames=120,worker_frames=120,ocr_damage=120,timeline_cuts=1,unique_exports=True,previous_export_preserved=True)
        except BaseException:
            import traceback
            report['error']=traceback.format_exc()
        destination=Path(sys.argv[sys.argv.index('--self-test')+1])
        destination.write_text(json.dumps(report,indent=2),encoding='utf-8')
        if not report['passed']:raise SystemExit(1)
    else:
        import app_ui
        app_ui.main()

if __name__=='__main__':main()
