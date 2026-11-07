#!/usr/bin/env python3
"""Compile an inspected edit plan into cached clips and caption layout.

This creates no producer/reviewer PASS and performs no publication or network I/O.
"""
from pathlib import Path
import argparse, datetime, hashlib, json, os, shutil, subprocess, sys, time, re, math
from layout import make_pages, contains
from production_preflight import require_ready

def sha(path):
    with open(path,'rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def write(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(data,indent=2)+'\n');temp.replace(path)

# Owner edit upgrade 7 Nov 2026: one consistent, subtle channel look (applied to footage only, never captions).
GRADES={'none':'none','fls-warm':'contrast(1.06) saturate(1.08) sepia(0.06) brightness(1.01)'}

def validate_plan(plan):
    fps=plan['fps']; assert fps==30, 'Current kit is verified at30fps'
    cursor=0
    for s in plan['shots']:
        assert s['startFrame']==cursor and s['endFrame']>cursor, 'Timeline gap or overlap'
        cursor=s['endFrame']
        assert s['sourceStart']>=0
        assert all(type(n)is int and 0<=n<s['endFrame']-s['startFrame'] for n in s.get('inspectionLocalFrames',[])), 'Inspection frames must belong to the actual shot'
        assert abs((s['sourceEnd']-s['sourceStart'])-(s['endFrame']-s['startFrame'])/fps)<1/fps, 'Source clock range must match the natural-speed output duration'
        assert s['mode'] in ['portrait','context']
        assert isinstance(s.get('protectedOutputRegions'),list) and s['protectedOutputRegions'], 'Inspect the full moving subject before layout'
        assert s.get('inspectionNote'), 'Provide actual source inspection observations'
        x,y,w,h=s['crop']; sw,sh=s['sourceSize']
        assert min(x,y)>=0 and min(w,h)>0 and x+w<=sw and y+h<=sh, 'Crop out of bounds'
        if s['mode']=='portrait':
            assert abs(w/h-9/16)<0.003, 'Portrait aspect ratio mismatch'
            assert 1080/w <= 2.0, 'Excessive portrait enlargement; use a wider view or a better source'
        else:
            assert w/h>=1.0, 'Context view requires a wide source region'
            assert 1080/w<=2.0, 'Context view cannot restore missing source detail'
            assert 420+1080*h/w<=1600, 'Context foreground exceeds its display region'
        if 'prepareSourceSeek' in s:
            assert s.get('sourceSeekEvidence') and abs(s['prepareSourceSeek']-s['sourceStart'])<=1001/30000, 'Decoder frame selection must stay within one original source frame'
        if s.get('cropXExpression'):
            expr=s['cropXExpression'];assert isinstance(expr,str) and len(expr)<=256 and re.fullmatch(r'[0-9.n +*/(),-]+',expr.replace('clip','')) and 'n' in expr,'Only bounded numeric crop tracking is accepted'
            assert s.get('cropTrackEvidence') and isinstance(s.get('cropXBounds'),list) and len(s['cropXBounds'])==2 and 0<=s['cropXBounds'][0]<=s['cropXBounds'][1] and s['cropXBounds'][1]+w<=sw,'Track requires inspected safe extent'
        for region in s.get('protectedSourceRegions',[]):
            assert contains([x,y,x+w,y+h],region,s.get('subjectPadding',16)), 'Crop clips the inspected subject envelope'
        if 'punchIn' in s:
            z=s['punchIn']; assert type(z) in (int,float) and 1.0<=z<=1.10, 'Punch-in zoom must be between 1.00 and 1.10'
            assert s.get('punchInReason'), 'Punch-in needs a story reason (reaction, look, punchline)'
            assert (1080/w)*z<=2.0, 'Punch-in would over-enlarge the source'
            vis=[540-540/z,960-960/z,540+540/z,960+960/z]
            for region in s['protectedOutputRegions']:
                assert contains(vis,region,0), 'Punch-in would cut off the protected subject'
        assert s.get('deinterlace') in [True,False]
        if s['deinterlace']: assert s.get('interlaceEvidence'), 'Deinterlacing needs inspected source evidence'
    assert cursor==plan['durationFrames'], 'Duration does not match shots'
    if 'grade' in plan:
        assert plan['grade'] in GRADES, 'Unknown colour grade; use one of '+', '.join(GRADES)

def main():
    started=time.monotonic()
    ap=argparse.ArgumentParser();ap.add_argument('--plan',required=True);ap.add_argument('--project',required=True);ap.add_argument('--scratch',required=True);ap.add_argument('--preview-only',action='store_true');args=ap.parse_args()
    p=Path(args.project).resolve();scratch=Path(args.scratch).resolve();plan=json.loads(Path(args.plan).read_text());validate_plan(plan)
    if not args.preview_only:
        require_ready(p,plan)
    assert str(scratch).startswith('/dev/shm/fls-'), 'Use a bounded owned RAM workspace'
    scratch.mkdir(mode=0o700,exist_ok=True)
    font=p/'public/fonts/NotoSans-Bold.ttf';duration_ms=plan['durationFrames']*1000/plan['fps']
    pages=make_pages(plan['words'],plan['shots'],font,plan['fps'],duration_ms)
    # All schema, word-clock, font, face-zone and source checks precede encoding.
    if not args.preview_only:
        sys.path.insert(0,str(p.parent/'reel-autopilot/scripts'))
        import control as C
        C._require_production_disk(C.settings(),p)
    sources={};source_probes={}
    for s in plan['shots']:
        src=Path(s['sourceFile']).resolve()
        if str(src)not in sources:
            sources[str(src)]=sha(src)
            source_probes[str(src)]=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=width,height:format=duration','-of','json',str(src)]))
        digest=sources[str(src)];probe=source_probes[str(src)]
        assert digest==s['sourceSha256'], 'Source bytes changed'
        assert [probe['streams'][0]['width'],probe['streams'][0]['height']]==s['sourceSize'], 'Source dimensions differ'
        assert s['sourceEnd']<=float(probe['format']['duration'])+1/30, 'Source endpoint beyond the actual media'
    audio=Path(plan['audioFile']).resolve();assert sha(audio)==plan['audioSha256'], 'Mixed audio changed'
    audio_probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','a:0','-show_entries','stream=codec_name:format=duration','-of','json',str(audio)]))
    assert audio_probe.get('streams') and audio_probe['streams'][0]['codec_name']=='aac', 'Use the final AAC mix for deterministic MP4 remuxing'
    audio_seconds=float(audio_probe['format']['duration'])
    assert abs(audio_seconds-duration_ms/1000)<0.08, 'Use the exact complete composition audio mix'
    rows=[];prepared=[];public=scratch/'public';(public/'clips').mkdir(parents=True,exist_ok=True);(public/'fonts').mkdir(exist_ok=True)
    shutil.copy2(font,public/'fonts'/font.name)
    # Read-only symlink, followed by renderer staging; original mixed audio stays owned by its project.
    audio_target=public/'mix.m4a'
    if audio_target.is_symlink(): assert audio_target.resolve()==audio
    elif audio_target.exists(): assert sha(audio_target)==plan['audioSha256']
    else: audio_target.symlink_to(audio)
    for s in plan['shots']:
        spec={k:s.get(k) for k in ['sourceSha256','sourceStart','sourceEnd','startFrame','endFrame','mode','crop','deinterlace','cropXExpression','cropXBounds','prepareSourceSeek']};spec.update(fps=30,crf=16,preset='veryfast',filterVersion=1)
        key=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest()
        clip_dir=public/'clips' if args.preview_only else p/'public/clips'
        clip_dir.mkdir(parents=True,exist_ok=True)
        out=clip_dir/f'{key}.mp4';receipt=clip_dir/f'{key}.json'
        cached=out.exists() and receipt.exists() and sha(out)==json.loads(receipt.read_text()).get('sha256')
        if not cached:
            assert not out.exists(), 'Retain a partial output for diagnosis; use a new scratch directory'
            assert shutil.disk_usage(scratch).free>560*1024**2, 'RAM reserve unavailable'
            x,y,cw,ch=s['crop'];x=s.get('cropXExpression',x);base=('bwdif=mode=send_frame:parity=auto:deint=all,' if s['deinterlace'] else '')+f"crop={cw}:{ch}:'{x}':{y},setpts=PTS-STARTPTS"
            if s['mode']=='portrait': vf=f'{base},scale=1080:1920:flags=lanczos,fps=30,setsar=1';flt=['-vf',vf]
            else:
                graph=f'[0:v]{base},split=2[bg][fg];[bg]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=24,eq=brightness=-0.25[b];[fg]scale=1080:-2:flags=lanczos[f];[b][f]overlay=0:420,fps=30,setsar=1[v]'
                flt=['-filter_complex',graph,'-map','[v]']
            cmd=['ffmpeg','-nostdin','-v','error','-threads','1','-ss',str(s.get('prepareSourceSeek',s['sourceStart'])),'-i',str(s['sourceFile']),*flt,'-an','-frames:v',str(s['endFrame']-s['startFrame']),'-c:v','libx264','-threads','1','-filter_threads','1','-filter_complex_threads','1','-preset','veryfast','-crf','16','-pix_fmt','yuv420p','-movflags','+faststart',str(out)]
            subprocess.run(cmd,check=True,timeout=120)
            count=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-count_frames','-show_entries','stream=nb_read_frames','-of','json',str(out)]))['streams'][0]['nb_read_frames']
            assert int(count)==s['endFrame']-s['startFrame'], 'Prepared clip frame count mismatch'
            write(receipt,{'spec':spec,'sha256':sha(out),'frames':int(count),'command':cmd})
        staged=public/'clips'/out.name
        if staged!=out:
            if staged.is_symlink(): assert staged.resolve()==out.resolve()
            elif staged.exists(): assert sha(staged)==sha(out)
            else: staged.symlink_to(out)
        rows.append({'shot':s['id'],'cacheHit':cached,'sha256':sha(out),'file':str(out)})
        prepared.append({**s,'src':f'clips/{key}.mp4'})
    edit={'fps':30,'durationFrames':plan['durationFrames'],'audio':'mix.m4a','shots':prepared,'grade':GRADES[plan.get('grade','none')]}
    write(p/'src/edit.json',edit);write(p/'src/timeline.json',edit);write(p/'src/pages.json',pages);write(p/'src/caption-pages.json',pages);write(p/'research/final-edit-plan.json',plan)
    write(p/'audit/compiled.json',{'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'planSha256':sha(p/'research/final-edit-plan.json'),'inputPlanSha256':sha(args.plan),'publicDir':str(public),'scratch':str(scratch),'clips':rows,'pages':len(pages),'elapsedSeconds':time.monotonic()-started,'previewOnly':args.preview_only,'isProducerApproval':False,'requiresActualVisualInspection':True,'sourceProbes':source_probes})
    print(json.dumps({'clips':len(rows),'cacheHits':sum(x['cacheHit'] for x in rows),'pages':len(pages),'elapsedSeconds':round(time.monotonic()-started,3)}))

if __name__=='__main__':main()
