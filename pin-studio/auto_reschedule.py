"""Plan local overdue Pins into later days of their original New York month."""
from collections import Counter
from datetime import datetime,time,timedelta,timezone
from zoneinfo import ZoneInfo

ZONE=ZoneInfo('America/New_York')
ELIGIBLE=('draft','ready','missed','failed','scheduled')
HISTORY=('exported','uploaded','published','publishing','uncertain')


def instant(value):
    parsed=datetime.fromisoformat(value.replace('Z','+00:00'))
    if parsed.tzinfo is None:parsed=parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def eligible(pin,now,protected):
    if pin.get('removed_at') or pin['id'] in protected or pin['status'] not in ELIGIBLE or pin.get('exported_batch') or not pin.get('scheduled_at'):return False
    try:due=instant(pin['scheduled_at'])
    except (ValueError,TypeError):return False
    if due>now:return False
    # Keep the existing direct-API publishing window; the live publisher may
    # still send a scheduled Pin during its fifteen-minute grace period.
    return not (pin['status']=='scheduled' and pin.get('workflow')!='csv' and now-due<=timedelta(minutes=15))


def plan(pins,now,canonical_url,check_rules,protected=(),sites=None,daily_limit=22):
    now=now.astimezone(timezone.utc);today=now.astimezone(ZONE).date();protected=set(protected)
    due=[p for p in pins if (sites is None or p['site_id'] in sites) and eligible(p,now,protected)]
    due.sort(key=lambda p:(instant(p['scheduled_at']),p.get('created_at',''),p['id']))
    due_ids={p['id'] for p in due};reservations=[]
    for p in pins:
        if p['id'] in due_ids or not p.get('scheduled_at') or p.get('removed_at') and p['status'] not in HISTORY:continue
        try:at=instant(p['scheduled_at'])
        except (ValueError,TypeError):continue
        reservations.append((p['site_id'],canonical_url(p['link']),at,at.astimezone(ZONE).date()))
    counts=Counter((site,day) for site,_,_,day in reservations)
    occupied={(site,at) for site,_,at,_ in reservations}
    moves=[];blocked=[]
    for p in due:
        original=instant(p['scheduled_at']).astimezone(ZONE)
        day=max(today+timedelta(days=1),original.date()+timedelta(days=1))
        minute=original.hour*60+original.minute
        preferred=minute if 12*60<=minute<=23*60+59 else 13*60
        minutes=[preferred]+[m for m in range(12*60,24*60,15) if m!=preferred]+([1439] if preferred!=1439 else [])
        url=canonical_url(p['link']);found=None;rule_error=''
        while (day.year,day.month)==(original.year,original.month):
            if counts[p['site_id'],day]<daily_limit:
                sample=datetime.combine(day,time(preferred//60,preferred%60),ZONE).astimezone(timezone.utc)
                proposed={**p,'scheduled_at':sample.isoformat(),'schedule_timezone':'America/New_York'}
                error=check_rules(proposed)
                if error:rule_error=error
                else:
                    for minute in minutes:
                        at=datetime.combine(day,time(minute//60,minute%60),ZONE).astimezone(timezone.utc)
                        if (p['site_id'],at) in occupied:continue
                        if any(site==p['site_id'] and key==url and (abs((at-other).total_seconds())<48*3600 or abs((day-other_day).days)<2) for site,key,other,other_day in reservations):continue
                        found=at;break
            if found:break
            day+=timedelta(days=1)
        if found:
            status='draft' if p['status']=='missed' else p['status']
            moves.append({'id':p['id'],'site_id':p['site_id'],'title':p['title'],'from_at':p['scheduled_at'],'to_at':found.isoformat(),'status':status})
            reservations.append((p['site_id'],url,found,day));counts[p['site_id'],day]+=1;occupied.add((p['site_id'],found))
        else:
            reason='No suitable later date remains in this Pin’s New York calendar month. Future dates keep at most 22 Pins per day and two days/48 hours between the same URL.'
            if rule_error:reason+=' '+rule_error
            blocked.append({'id':p['id'],'site_id':p['site_id'],'title':p['title'],'from_at':p['scheduled_at'],'reason':reason})
    return {'moves':moves,'blocked':blocked}
