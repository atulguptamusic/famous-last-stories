#!/usr/bin/env python3
"""Bounded owner-analytics refresh. Platform reads only; never publishes/schedules.

refresh: complete inventories, Page metrics, recent Reel snapshots, matched-age YT
launches, earnings and audience. snapshot: recent Facebook counters only. report:
rebuild from a saved refresh. Raw responses are token-redacted before persistence.
"""
from __future__ import annotations
import argparse, collections, importlib.util, json, os, re, socket, statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone, date
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
W = ROOT.parents[1]
PAGE = '106862918927256'
CHANNEL = 'UCRkGptwmCfQzKp_wDEYHNzQ'
PACIFIC = ZoneInfo('America/Los_Angeles')
EASTERN = ZoneInfo('America/New_York')
METRICS = 'views,engagedViews,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,comments,shares,subscribersGained,subscribersLost'
PAGE_METRICS = ['page_media_view','page_video_views','page_video_view_time','page_post_engagements','page_daily_follows_unique','page_daily_unfollows_unique','monetization_approximate_earnings','page_follows_country','page_fans_online_per_day']
socket.setdefaulttimeout(45)

def now(): return datetime.now(timezone.utc)
def parse(v): return datetime.fromisoformat(v.replace('Z','+00:00'))
def load(p, default=None):
    return json.loads(p.read_text()) if p.exists() else default
def save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    temp=p.with_suffix(p.suffix+'.tmp')
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False)+'\n')
    temp.replace(p)
def module(name, relative):
    spec=importlib.util.spec_from_file_location(name,W/relative)
    result=importlib.util.module_from_spec(spec);spec.loader.exec_module(result);return result
def error(e): return {'available':False,'errorType':type(e).__name__}
def ratio(num,den): return num/den if num is not None and den else None
def change(a,b): return (a/b-1)*100 if a is not None and b else None
def median(values):
    values=[x for x in values if isinstance(x,(int,float))]
    return statistics.median(values) if values else None
def artist(title):
    rules=[('Simon/Garfunkel','paul simon|garfunkel'),('Beatles','beatles|lennon|mccartney|george harrison|ringo|here comes the sun|george martin'),('Queen/Freddie','queen|freddie|brian may|bohemian'),('Prince','prince|purple rain'),('Oasis','oasis|gallagher|noel|liam'),('Michael Jackson','michael jackson|moonwalk|chris tucker'),('Hendrix','hendrix'),('Guns N Roses','slash|axl|guns n'),('Led Zeppelin','zeppelin|jimmy page|robert plant|bonham'),('Amy Winehouse','winehouse'),('Kurt/Nirvana','cobain|nirvana'),('Other','.*')]
    return next(a for a,p in rules if re.search(p,title,re.I))
def windows(end):
    return {f'{period}{days}': [str(end-timedelta(days=days*(offset+1)-1)),str(end-timedelta(days=days*offset))] for days in (7,28) for offset,period in enumerate(('current','previous'))}

def facebook(out, max_videos=160, snapshot_only=False):
    helper=module('fls_fb_analytics','analytics-page-health-20260830/collect_facebook_audit.py')
    token=helper.TOKEN_PATH.read_text().strip()
    def store(name,obj): save(out/'facebook'/name,helper.redact(obj,token))
    def reader(): return helper.GraphReader(token)
    graph=reader()
    ident=graph.get('/'+PAGE,{'fields':'id,name,followers_count,fan_count,link'})
    if not ident.get('ok') or ident.get('payload',{}).get('id')!=PAGE:
        store('identity-error.json',ident);raise RuntimeError('Facebook owner identity unavailable')
    store('identity.json',ident)
    inv=graph.get_all('/'+PAGE+'/videos',{'fields':'id,title,description,created_time,published,permalink_url,length','limit':'100'})
    store('inventory.json',inv)
    if not all(p.get('ok') for p in inv['pages']): raise RuntimeError('Incomplete Facebook inventory')
    videos=sorted({v['id']:v for v in inv['rows']}.values(),key=lambda v:v['created_time'],reverse=True)
    save(out/'facebook/videos.json',videos)
    recent=[v for v in videos if (now()-parse(v['created_time'])).total_seconds()<86400*(9 if snapshot_only else 35)]
    selected=recent[:max_videos]
    def one(v):
        try: result=reader().get('/'+v['id']+'/video_insights')
        except Exception as e: result=error(e)
        store('video-insights/'+v['id']+'.json',result)
        metric={m['name']:m['values'][0]['value'] for m in result.get('payload',{}).get('data',[]) if m.get('values')}
        social=metric.get('post_video_social_actions')
        initial=metric.get('blue_reels_play_count');avg=metric.get('post_video_avg_time_watched')
        title=v.get('title') or (v.get('description') or '').split('\n')[0]
        captured=result.get('captured_at') or now().isoformat()
        return {'id':v['id'],'title':title,'artist':artist(title),'publishedAt':v['created_time'],'capturedAt':captured,'ageHours':(parse(captured)-parse(v['created_time'])).total_seconds()/3600,'duration':v.get('length'),'insightsOk':result.get('ok',False),'plays':metric.get('fb_reels_total_plays'),'initialPlays':initial,'replays':metric.get('fb_reels_replay_count'),'shares':social.get('SHARE',0) if social is not None else None,'comments':social.get('COMMENT',0) if social is not None else None,'attributedFollows':metric.get('post_video_followers'),'avgWatchSeconds':avg/1000 if avg is not None else None,'sharesPer1000InitialPlays':1000*social.get('SHARE',0)/initial if social is not None and initial else None}
    with ThreadPoolExecutor(max_workers=3) as pool: snapshots=list(pool.map(one,selected))
    save(out/'facebook/snapshots.json',snapshots)
    store('scope.json',{'inventoryCount':len(videos),'snapshotCount':len(selected),'recentCandidates':len(recent),'boundedLimit':max_videos,'snapshotSuccess':sum(v['insightsOk'] for v in snapshots),'snapshotOnly':snapshot_only,'capturedAt':now().isoformat()})
    if not snapshot_only:
        until=now().astimezone(PACIFIC).date()
        params={'period':'day','since':str(until-timedelta(days=62)),'until':str(until+timedelta(days=1))}
        for metric in PAGE_METRICS:
            try: result=graph.get('/'+PAGE+'/insights',dict(params,metric=metric))
            except Exception as e: result=error(e)
            store('page/'+metric+'.json',result)
        for period in ('week','days_28'):
            result=graph.get('/'+PAGE+'/insights',dict(params,metric='page_total_media_view_unique',period=period))
            store('page/unique-'+period+'.json',result)
    return {'inventory':len(videos),'snapshots':len(snapshots),'followers':ident['payload'].get('followers_count')}

def youtube(out):
    helper=module('fls_yt_analytics','analytics-page-health-20260830/collect_youtube_health.py')
    credentials=helper.Credentials.from_authorized_user_file(str(helper.TOKEN_PATH))
    if credentials.expired and credentials.refresh_token: credentials.refresh(helper.Request())
    yt=helper.build('youtube','v3',credentials=credentials,cache_discovery=False)
    analytics=helper.build('youtubeAnalytics','v2',credentials=credentials,cache_discovery=False)
    channel=yt.channels().list(part='snippet,statistics,contentDetails',mine=True).execute()['items'][0]
    if channel['id']!=CHANNEL: raise RuntimeError('YouTube owner identity mismatch')
    save(out/'youtube/channel.json',channel)
    ids=[];token=None
    for _ in range(100):
        p=yt.playlistItems().list(part='contentDetails',playlistId=channel['contentDetails']['relatedPlaylists']['uploads'],maxResults=50,pageToken=token).execute()
        ids.extend(x['contentDetails']['videoId'] for x in p.get('items',[]));token=p.get('nextPageToken')
        if not token: break
    if token: raise RuntimeError('YouTube inventory exceeds bounded 100 pages')
    # Previously seen IDs protect against occasional pagination omissions.
    prior=load(W/'analytics-performance-20261001/raw/youtube/videos.json',[])
    ids=list(dict.fromkeys(ids+[v['id'] for v in prior]))
    videos=[]
    for i in range(0,len(ids),50):
        videos+=yt.videos().list(part='snippet,statistics,contentDetails,status',id=','.join(ids[i:i+50])).execute().get('items',[])
    videos=list({v['id']:v for v in videos}.values());save(out/'youtube/videos.json',videos)
    def q(name,**kwargs):
        result=helper.analytics_query(analytics,**kwargs);save(out/'youtube'/(name+'.json'),result);return result
    today=now().astimezone(PACIFIC).date()
    daily=q('daily',startDate=str(today-timedelta(days=63)),endDate=str(today-timedelta(days=1)),dimensions='day',metrics=METRICS,sort='day')
    if not daily.get('available') or not daily.get('rows'): raise RuntimeError('YouTube daily metrics unavailable')
    latest=max(date.fromisoformat(x['day']) for x in daily['rows'])
    end=min(latest,today-timedelta(days=3));win=windows(end)
    for name,(lo,hi) in win.items():
        q(name,startDate=lo,endDate=hi,metrics=METRICS)
    for name in ('current7','previous7'):
        lo,hi=win[name]
        for i in range(0,len(videos),150):
            q(name+'-videos-'+str(i//150),startDate=lo,endDate=hi,metrics=METRICS,dimensions='video',filters='video=='+','.join(v['id'] for v in videos[i:i+150]),maxResults=200,sort='-views')
    lo,hi=win['current28']
    for dim,met in [('country','views,estimatedMinutesWatched,subscribersGained'),('insightTrafficSourceType','views,engagedViews'),('creatorContentType','views,engagedViews')]:
        q('audience-'+dim,startDate=lo,endDate=hi,metrics=met,dimensions=dim)
    q('revenue',startDate=lo,endDate=hi,metrics=helper.REVENUE_METRICS)
    groups=collections.defaultdict(list)
    for v in videos:
        d=parse(v['snippet']['publishedAt']).astimezone(PACIFIC).date()
        duration=helper.duration_seconds(v['contentDetails']['duration'])
        if v['status']['privacyStatus']=='public' and 0<duration<=180 and end-timedelta(days=30)<=d<=end-timedelta(days=3): groups[d].append(v['id'])
    for d,group in sorted(groups.items()):
        result=q('first3/'+str(d),startDate=str(d+timedelta(days=1)),endDate=str(d+timedelta(days=3)),metrics=METRICS,dimensions='video',filters='video=='+','.join(group),maxResults=200,sort='-views')
        result['requestedIds']=group;result['publicationDate']=str(d);save(out/'youtube/first3'/(str(d)+'.json'),result)
    save(out/'youtube/scope.json',{'capturedAt':now().isoformat(),'inventoryCount':len(videos),'latestReturnedDay':str(latest),'reportCutoff':str(end),'reportingTimezone':'America/Los_Angeles','windows':win,'monetaryScopePresent':'https://www.googleapis.com/auth/yt-analytics-monetary.readonly' in (credentials.scopes or []),'first3Definition':'First three complete Pacific reporting dates after publication; not exact elapsed 72 hours.'})
    return {'inventory':len(videos),'subscribers':channel['statistics'].get('subscriberCount'),'cutoff':str(end)}

def fb_series(record):
    series=record.get('payload',{}).get('data',[])
    if not record.get('ok') or not series: return {},None
    result={}
    for v in series[0].get('values',[]):
        result[str(parse(v['end_time']).astimezone(PACIFIC).date()-timedelta(days=1))]=v['value']
    return result,series[0].get('description')
def complete_sum(series,lo,hi):
    ds=[str(date.fromisoformat(lo)+timedelta(days=n)) for n in range((date.fromisoformat(hi)-date.fromisoformat(lo)).days+1)]
    values=[series.get(d) for d in ds]
    return sum(values) if all(isinstance(v,(int,float)) for v in values) else None
def aggregate_unique(record,end):
    series,_=fb_series(record)
    return series.get(end)
def report(out):
    out=out.resolve()
    capture=load(out/'capture.json',{})
    report_time=parse(capture.get('finishedAt') or capture.get('startedAt') or now().isoformat())
    raw=out/'raw'
    yscope=load(raw/'youtube/scope.json',{})
    yvideos={v['id']:v for v in load(raw/'youtube/videos.json',[])}
    periods={}
    validation=[]
    for name,(lo,hi) in yscope.get('windows',{}).items():
        report=load(raw/'youtube'/(name+'.json'),{})
        if report.get('available') and len(report.get('rows',[]))==1:
            row=report['rows'][0];row['netSubscribers']=row['subscribersGained']-row['subscribersLost']
            row['sharesPer1000EngagedViews']=1000*ratio(row['shares'],row['engagedViews']) if row['engagedViews'] else None
            row['netSubscribersPer1000EngagedViews']=1000*ratio(row['netSubscribers'],row['engagedViews']) if row['engagedViews'] else None
            periods[name]={'start':lo,'end':hi,**row}
            daily=load(raw/'youtube/daily.json',{}).get('rows',[])
            got=[d for d in daily if lo<=d['day']<=hi]
            validation.append({'check':name+' daily views reconcile','pass':sum(d['views'] for d in got)==row['views'] and len(got)==int(name.replace('current','').replace('previous',''))})
    launches=[];missing=[]
    for p in (raw/'youtube/first3').glob('*.json'):
        q=load(p,{});got={r['video']:r for r in q.get('rows',[])};missing += [v for v in q.get('requestedIds',[]) if v not in got]
        for vid,row in got.items():
            v=yvideos[vid];pub=parse(v['snippet']['publishedAt'])
            launches.append({'id':vid,'title':v['snippet']['title'],'artist':artist(v['snippet']['title']),'publishedAt':pub.isoformat(),'publishDateLA':q['publicationDate'],'hourEastern':pub.astimezone(EASTERN).hour,'slot3hEastern':(pub.astimezone(EASTERN).hour//3)*3,'first3':row})
    def groups(key):
        result={}
        for k in sorted({str(v[key]) for v in launches}):
            vs=[v for v in launches if str(v[key])==k]
            result[k]={'n':len(vs),'medianViews':median([v['first3']['views'] for v in vs]),'medianAVP':median([v['first3']['averageViewPercentage'] for v in vs]),'medianSharesPer1000EngagedViews':median([1000*v['first3']['shares']/v['first3']['engagedViews'] for v in vs if v['first3']['engagedViews']])}
        return result
    fpage={};end=report_time.astimezone(PACIFIC).date()-timedelta(days=2)
    for metric in PAGE_METRICS:
        r=load(raw/'facebook/page'/(metric+'.json'),{});series,description=fb_series(r)
        fpage[metric]={'available':bool(series),'description':description,'series':series}
    earnings=fpage['monetization_approximate_earnings']['series']
    numeric_dates=[date.fromisoformat(k) for k,v in earnings.items() if isinstance(v,(int,float))]
    if numeric_dates: end=min(end,max(numeric_dates))
    fwins=windows(end);facebook_periods={}
    for name,(lo,hi) in fwins.items():
        row={'start':lo,'end':hi}
        for metric in PAGE_METRICS[:7]: row[metric]=complete_sum(fpage[metric]['series'],lo,hi)
        row['uniqueMediaViewers']=aggregate_unique(load(raw/'facebook/page'/('unique-'+('week' if name.endswith('7') else 'days_28')+'.json'),{}),hi)
        facebook_periods[name]=row
    current=facebook_periods['current7'];earn=current.get('monetization_approximate_earnings')
    fbgoal={'targetDailyUSD':50,'metric':'Meta Monetization Approximate Earnings in USD','actual7dayTotalUSD':earn,'actual7dayDailyAverageUSD':earn/7 if earn is not None else None,'target7dayUSD':350,'gapToDailyTargetUSD':50-earn/7 if earn is not None else None,'targetAttainmentPercent':earn/350*100 if earn is not None else None,'period':[current['start'],current['end']],'isFinalizedPayout':False,'isProfit':False,'guaranteedOutcome':False}
    fsnaps=load(raw/'facebook/snapshots.json',[])
    snapshots=[]
    for p in (ROOT/'runs').glob('*/raw/facebook/snapshots.json'): snapshots.extend(load(p,[]))
    # Age windows need frequent reads; actual capture age is retained, never invented.
    age_score={}
    for target,tolerance in [(24,3),(72,3),(168,6)]:
        chosen={}
        for v in snapshots:
            if v.get('plays') is None or abs(v['ageHours']-target)>tolerance or (report_time-parse(v['publishedAt'])).days>56 or parse(v['capturedAt'])>report_time: continue
            old=chosen.get(v['id'])
            if not old or abs(v['ageHours']-target)<abs(old['ageHours']-target):chosen[v['id']]=v
        age_score[str(target)]={'targetAgeHours':target,'toleranceHours':tolerance,'n':len(chosen),'medianPlays':median([v['plays'] for v in chosen.values()]),'medianSharesPer1000InitialPlays':median([v['sharesPer1000InitialPlays'] for v in chosen.values()]),'rows':list(chosen.values())}
    byvideo=[]
    for p in (raw/'youtube').glob('current7-videos-*.json'):
        byvideo.extend(load(p,{}).get('rows',[]))
    byvideo=sorted(byvideo,key=lambda r:r['views'],reverse=True)
    winners=[{'id':v['video'],'title':yvideos.get(v['video'],{}).get('snippet',{}).get('title'),'viewsCurrent7':v['views'],'shares':v['shares'],'averageViewPercentage':v['averageViewPercentage']} for v in byvideo[:10]]
    geo=load(raw/'youtube/audience-country.json',{}).get('rows',[])
    country=sorted(geo,key=lambda v:v['views'],reverse=True)
    online=load(raw/'facebook/page/page_fans_online_per_day.json',{})
    money=load(raw/'youtube/revenue.json',{})
    result={'capturedAt':load(out/'capture.json',{}).get('finishedAt'),'facebook':{'followers':load(raw/'facebook/identity.json',{}).get('payload',{}).get('followers_count'),'scope':load(raw/'facebook/scope.json',{}),'periods':facebook_periods,'earningsGoal':fbgoal,'countries':fpage['page_follows_country'],'ageAlignedSnapshots':age_score,'recentSnapshots':fsnaps,'winnersRecentLifetime':sorted([v for v in fsnaps if v.get('plays') is not None and v['ageHours']>=72],key=lambda v:v['plays'],reverse=True)[:10]},'youtube':{'subscribers':load(raw/'youtube/channel.json',{}).get('statistics',{}).get('subscriberCount'),'scope':yscope,'periods':periods,'revenue':money,'first3MissingIds':missing,'first3Launches':launches,'first3ByArtist':groups('artist'),'first3ByEastern3hourWindow':groups('slot3hEastern'),'countryRows':country,'winnersCurrent7':winners},'timing':{'onlineAudienceAvailable':bool(online.get('ok') and online.get('payload',{}).get('data')),'slotsAreExperiment':True,'postingHourCausalEffectEstablished':False,'uploadProxyCausalEffectEstablished':False,'proposedTimezone':'America/New_York','proposedSlots':['07:00','09:00','11:00','13:00','15:00','17:00','19:00','21:00'],'rationale':'Follow the current configured cadence, daily ceiling, slots and minimum gap. The listed provisional slots are historical, not the current schedule. Rotate artist/format across configured hours and compare matched-age outcomes; no proven viral time is established.'},'validation':validation,'limits':['YouTube first3 means complete Pacific dates, not exact elapsed 72 hours.','Facebook lifetime plays include replays; shares use initial plays denominator.','Average viewed percentage is not completion or swipe-away rate.','Unavailable earnings remain unavailable, never zero. Facebook earnings are estimated revenue, not payout or profit.','No causal claim about proxy, timing, captions, duration, or higher volume.','Daily unique audience/follow measures are not summed into deduplicated period reach.','Facebook recent insights are bounded; scope states coverage.','Revenue target is an aspiration without a promised date; expenses and rights-related revenue deductions are not fully measured.']}
    # Remove misleading sums of daily unique follow events; they remain available as daily series.
    for row in result['facebook']['periods'].values():
        row['sumDailyEstimatedFollows']=row.pop('page_daily_follows_unique')
        row['sumDailyEstimatedUnfollows']=row.pop('page_daily_unfollows_unique')
    # Deterministic review flags, not automatic publishing/cadence changes.
    def cohort_score(rows,lo,hi,platform):
        chosen=[v for v in rows if lo<=parse(v['publishedAt']).astimezone(PACIFIC).date()<=hi]
        if platform=='youtube':
            views=[v['first3']['views'] for v in chosen]
            shares=[1000*v['first3']['shares']/v['first3']['engagedViews'] for v in chosen if v['first3']['engagedViews']]
            follow=[1000*(v['first3']['subscribersGained']-v['first3']['subscribersLost'])/v['first3']['engagedViews'] for v in chosen if v['first3']['engagedViews']]
        else:
            views=[v['plays'] for v in chosen]
            shares=[v['sharesPer1000InitialPlays'] for v in chosen]
            follow=[1000*v['attributedFollows']/v['initialPlays'] for v in chosen if v.get('attributedFollows') is not None and v.get('initialPlays')]
        return {'publicationDates':[str(lo),str(hi)],'n':len(chosen),'medianViews':median(views),'medianSharesPer1000':median(shares),'medianFollowsOrNetSubscribersPer1000':median(follow)}
    feedback={}
    for platform,rows,end_date in [('youtube',launches,date.fromisoformat(yscope.get('reportCutoff',str(end)))-timedelta(days=3)),('facebook',age_score['72']['rows'],report_time.astimezone(PACIFIC).date()-timedelta(days=4))]:
        current_cohort=cohort_score(rows,end_date-timedelta(days=6),end_date,platform)
        previous_cohort=cohort_score(rows,end_date-timedelta(days=13),end_date-timedelta(days=7),platform)
        view_change=change(current_cohort['medianViews'],previous_cohort['medianViews'])
        share_change=change(current_cohort['medianSharesPer1000'],previous_cohort['medianSharesPer1000'])
        sufficient=min(current_cohort['n'],previous_cohort['n'])>=10 and view_change is not None and share_change is not None
        flag='REVIEW_DECLINE' if sufficient and view_change<=-20 and share_change<=-20 else ('MONITOR' if sufficient else 'INSUFFICIENT_MATCHED_AGE_SAMPLE')
        feedback[platform]={'current':current_cohort,'previous':previous_cohort,'medianViewChangePct':view_change,'medianShareRateChangePct':share_change,'flag':flag,'automaticMutationsAllowed':False}
    result['editorialFeedback']=feedback
    save(out/'summary.json',result)
    def val(v,fmt=',.0f'):return format(v,fmt) if isinstance(v,(int,float)) else 'unavailable'
    y=periods.get('current7',{});yp=periods.get('previous7',{});fp=facebook_periods['previous7']
    text=f"""# Famous Last Stories — automated owner readout

Captured {result['capturedAt']}. Read-only owner API capture; no platform settings, schedules or uploads changed.

Facebook approximate earnings: **${val(fbgoal['actual7dayDailyAverageUSD'],'.2f')}/day** over {current['start']}–{current['end']}, versus the **$50/day** target. Seven-day estimate **${val(earn,'.2f')}**; prior comparable week **${val(fp.get('monetization_approximate_earnings'),'.2f')}**. This is estimated revenue, not payout or profit; no earnings guarantee.

YouTube: **{val(y.get('views'))} views**, **{val(y.get('netSubscribers'))} net subscribers**, and **{val(y.get('shares'))} shares** over {y.get('start','unavailable')}–{y.get('end','unavailable')}. Previous-week views: **{val(yp.get('views'))}**. Revenue report available: **{money.get('available',False)}**. Denied access is not zero earnings.

Facebook: **{val(current.get('page_video_views'))} video views over three seconds**, **{val(current.get('page_media_view'))} all-content media views**, and **{val(current.get('uniqueMediaViewers'))} deduplicated weekly unique media viewers**. Current followers **{val(result['facebook']['followers'])}**. Platform metrics are not interchangeable.

## Next 72-hour editorial decisions

- Review the fresh first-three-complete-day YouTube cohorts and Facebook 72±3-hour snapshots separately. Facebook matched-age sample currently {age_score['72']['n']}; absent historical snapshots remain unknown.
- Preserve 25–35-second single-story default, exact archival footage, original audio early, readable animated captions, and independent QA. Use a longer edit only when source material supplies another payoff.
- Favor fresh variants of the winning mechanisms shown below; never repeat an already posted story or copy a competing edit.
- With at least 10 matured videos in each comparable test group, flag a ≥20% fall in both median age-aligned views and share rate for review. Do not automatically delete uploads or change multiple creative variables. Fewer observations mean inconclusive, not failure.
- Follow the current configured cadence and daily ceiling. Posting volume is an experiment, not a guarantee that it grows revenue. A failed QA or blocked upload consumes its slot; never batch catch-up posts.
- Rotate artists and formats across the currently configured posting slots and retain the configured minimum gap. Audience-online timing unavailable means no claim of a proven viral hour. Reassess timing after two weeks with ≥10 matched-age posts per compared window.

## YouTube top current-week stories
"""
    for v in winners[:6]:text+=f"\n- {v['title']}: {v['viewsCurrent7']:,} period views."
    yc=feedback['youtube']['current'];ypc=feedback['youtube']['previous']
    text+=f"\n\nYouTube matched-age launch median: {val(yc['medianViews'])} views across {yc['n']} uploads published {yc['publicationDates'][0]}–{yc['publicationDates'][1]}, versus {val(ypc['medianViews'])} across {ypc['n']} in the prior cohort. Median share-rate change: {val(feedback['youtube']['medianShareRateChangePct'],'.1f')}%. Flag: {feedback['youtube']['flag']}. This separates new-upload results from older videos cooling down; it does not prove a creative cause.\n"
    text+='\n\n## Facebook recent lifetime leaders (different ages)\n'
    for v in result['facebook']['winnersRecentLifetime'][:6]:text+=f"\n- {v['title']}: {v['plays']:,} lifetime plays at {v['ageHours']/24:.1f} days."
    text+='\n\n## Limits\n\n'+'\n'.join('- '+v for v in result['limits'])+'\n'
    (out/'report.md').write_text(text)
    capture=load(out/'capture.json',{})
    services=capture.get('services',{})
    complete=set(services)=={'facebook','youtube'} and all(v.get('ok') for v in services.values())
    validated=bool(validation) and all(v['pass'] for v in validation)
    # A failed refresh must not replace the last usable owner-data decision file.
    pointer='latest.json' if complete and validated else 'latest-failed.json'
    save(ROOT/pointer,{'run':str(out),'summary':str(out/'summary.json'),'report':str(out/'report.md'),'capturedAt':result['capturedAt'],'validationAllPassed':validated,'collectionsComplete':complete})
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['refresh','snapshot','report'])
    parser.add_argument('--run',type=Path,help='Saved run directory for report')
    parser.add_argument('--max-videos',type=int,default=160)
    args=parser.parse_args()
    if not 1<=args.max_videos<=1000:parser.error('--max-videos must be 1–1000')
    if args.command=='report':
        out=args.run or Path(load(ROOT/'latest.json')['run']);result=report(out)
        print(json.dumps({'report':str(out/'report.md'),'facebookGoal':result['facebook']['earningsGoal']}));return
    out=ROOT/'runs'/now().strftime('%Y%m%dT%H%M%S.%fZ')
    out.mkdir(parents=True,exist_ok=False)
    capture={'startedAt':now().isoformat(),'command':args.command,'noExternalWrites':True,'services':{}}
    save(out/'capture.json',capture)
    tasks=[('facebook',lambda:facebook(out/'raw',args.max_videos,args.command=='snapshot'))]
    if args.command=='refresh':tasks.append(('youtube',lambda:youtube(out/'raw')))
    with ThreadPoolExecutor(max_workers=2) as pool:
        running=[(name,pool.submit(fn)) for name,fn in tasks]
        for name,future in running:
            try: capture['services'][name]={'ok':True,**future.result()}
            except Exception as e:capture['services'][name]={'ok':False,**error(e)}
            save(out/'capture.json',capture)
    capture['finishedAt']=now().isoformat();save(out/'capture.json',capture)
    if args.command=='refresh':report(out)
    else:save(ROOT/'latest-snapshot.json',{'run':str(out),'finishedAt':capture['finishedAt']})
    print(json.dumps({'run':str(out),**capture},indent=2))
    if any(not v['ok'] for v in capture['services'].values()):raise SystemExit(2)

if __name__=='__main__':main()
