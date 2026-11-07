from pathlib import Path
import importlib.util,json,sys,requests,hashlib
r=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('stockings_publisher',r/'scripts/publish.py');m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)
m.check_assets();p=m.p;result={}
y=p.read(p.PUBLISH/'youtube-upload-receipt.json');s=p.service();v=m.yt_inspect(s,y['video_id']);thumbs=v['snippet'].get('thumbnails',{})
k=next(k for k in ['maxres','standard','high','medium','default']if k in thumbs);u=thumbs[k]['url'];a=requests.get(u,timeout=45);a.raise_for_status();out=p.PUBLISH/'youtube-remote-cover.jpg';out.write_bytes(a.content);result['youtube']=dict(videoId=y['video_id'],kind=k,file=str(out.relative_to(r)),bytes=len(a.content))
f=p.read(p.PUBLISH/'facebook-upload-receipt.json');helper,c=p.facebook_client();a=c.session.get(f'{c.graph_base}/{f["video_id"]}',params={'fields':'thumbnails'},timeout=60);j=helper.api_response(a);preferred=[t for t in j.get('thumbnails',{}).get('data',[])if t.get('is_preferred')];assert len(preferred)==1
u=preferred[0]['uri'];a=requests.get(u,timeout=45);a.raise_for_status();out=p.PUBLISH/'facebook-remote-cover.jpg';out.write_bytes(a.content);result['facebook']=dict(videoId=f['video_id'],preferred=True,file=str(out.relative_to(r)),bytes=len(a.content))
result['approvedCoverSha256']=hashlib.sha256((r/'output/cover.jpg').read_bytes()).hexdigest();result['status']='FETCHED_FOR_VISUAL_VERIFICATION';p.save('remote-cover-check.json',result);print(json.dumps(result,indent=2))
