"""Private descriptive output only. Requires an approved, pre-existing POSIX directory."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time

import aep_collect as a

SCOPES=('fixed','dynamic')
MAX_VERSIONS=60
MAX_BYTES=12*1024*1024


def private_root(path, data):
    root=Path(path)
    if not root.is_absolute() or root.resolve(strict=True)!=root or not root.is_dir():
        raise ValueError('private directory required')
    for public in (Path(__file__).resolve().parents[1], Path(data).resolve()):
        if root.is_relative_to(public) or public.is_relative_to(root):
            raise ValueError('private path overlaps repository')
    if any((parent/'.git').is_file() or (parent/'.git'/'HEAD').exists() for parent in (root,*root.parents)):
        raise ValueError('private directory inside checkout')
    stat=root.stat()
    if stat.st_uid!=os.getuid() or stat.st_mode & 0o077:
        raise PermissionError('owner only directory required')
    return root


def encode(value):
    return json.dumps(value,sort_keys=True,allow_nan=False,separators=(',',':')).encode()


def read_state(root):
    for name in ('intel.json','previous.json'):
        path=root/name
        if path.is_symlink():
            raise ValueError('unsafe file')
        if not path.exists():
            continue
        try:
            if path.stat().st_size>MAX_BYTES:
                raise ValueError('oversize')
            wrapper=json.loads(path.read_bytes())
            state=wrapper['state']
            if (hashlib.sha256(encode(state)).hexdigest()!=wrapper['sha256']
                    or state['summary']['forward_eligible'] is not False
                    or not isinstance(state['versions'],list)):
                raise ValueError('invalid state')
            return state,name=='previous.json'
        except (ValueError,TypeError,KeyError):
            continue
    if (root/'intel.json').exists() or (root/'previous.json').exists():
        raise ValueError('no intact private state')
    return {'versions':[]},False


def read_summary(private):
    root=private_root(private,Path(__file__).resolve().parents[1]/'data')
    state,recovered=read_state(root)
    summary=state.get('summary')
    if summary and recovered:
        return dict(summary,status='recovered_backup',retained=True,recovered=True)
    return summary


def atomic(path,raw):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,prefix='.rhea-aep-intel-') as f:
        tmp=Path(f.name)
        try:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp,path)
        finally:
            tmp.unlink(missing_ok=True)


def signature(row):
    # Ignore new observation clocks, unrelated batch changes and moving commit URLs.
    fields={}
    for name,scope in row['revised'].items():
        details={}
        for code,item in scope['details'].items():
            details[code]={k:v for k,v in item.items() if k not in ('before','after')}
            for k in ('before','after'):
                src=row['sources'][item[k]]
                details[code][k]=src.get('revision','issuer')
        fields[name]={**scope,'details':details}
    return encode([row['date'],fields])


def downgrade(old,new):
    if new['date']!=old['date']:
        return new['date']<old['date']
    for name in SCOPES:
        prior=old['revised'][name]
        current=new['revised'][name]
        if prior['state']=='complete' and current['state']!='complete':
            return True
        for code,item in prior['details'].items():
            replacement=current['details'].get(code)
            if not replacement:
                return True
            for side in ('before','after'):
                before=old['sources'][item[side]].get('revision',0)
                after=new['sources'][replacement[side]].get('revision',0)
                if after<before:
                    return True
    return False


def record(root,day,row=None,failure=None):
    state,recovered=read_state(root)
    versions=state['versions']
    old=versions[-1] if versions else None
    status='failed'
    if row and not failure and not row['errors'] and any(s['n'] for s in row['revised'].values()):
        if old and downgrade(old,row):
            status='lower_quality'
        elif old and signature(row)==signature(old):
            status='unchanged'
        else:
            versions.append(row)
            status='accepted'
    elif row and not failure and not row['errors']:
        status='missing'
    best=versions[-1] if versions else None
    display=best or (row if status=='missing' else None)
    summary={'requested_date':day,'checked_at':a.now(),'status':status,
             'retained':bool(best and status!='accepted'),'forward_eligible':False,
             'date':display['date'] if display else None,
             'previous_date':display['previous_date'] if display else None,
             'observed_at':display['observed_at'] if display else None,
             'attempt_ref':row['ref'] if row else None,
             'ref':display['ref'] if display else None,'recovered':recovered,
             'failure':failure,'errors':row['errors'] if row else {},
             'attempt_search':row['search'] if row else {},
             'search':display['search'] if display else {}}
    for k in SCOPES:
        summary[k]=({key:v for key,v in display['revised'][k].items() if key!='details'}
                    if display else None)
    state={'summary':summary,'versions':versions[-MAX_VERSIONS:],
           'rejected':row if status in ('failed','lower_quality','missing') else None}
    while True:
        raw=encode({'state':state,'sha256':hashlib.sha256(encode(state)).hexdigest()})
        if len(raw)<=MAX_BYTES:
            break
        if len(state['versions'])<=1:
            raise ValueError('private store full')
        state['versions'].pop(0)
    target=root/'intel.json'
    if target.exists() and not recovered:
        atomic(root/'previous.json',target.read_bytes())
    atomic(target,raw)
    return summary


def run(data,private,receipts=None,load=None):
    import fcntl
    root=private_root(private,data)
    with os.fdopen(os.open(root/'.writer',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600),'r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for tmp in root.glob('.rhea-aep-intel-*'):
            if tmp.is_file() and not tmp.is_symlink():
                tmp.unlink()
        day=None
        started=time.monotonic()
        def bounded(url):
            left=45-(time.monotonic()-started)
            if left<=0:
                raise TimeoutError('review budget')
            return a._fetch_url(url,timeout=min(6,left))
        try:
            status=a.read(data/'status.json',{})
            if status.get('ok') is not True:
                raise ValueError('market update failed')
            day=a.daystr(status['date'])
            daily=a.read(data/'daily'/(day+'.json'),{})
            cov=daily.get('coverage',{})
            if daily.get('date')!=day or cov.get('TWSE',0)<800 or cov.get('TPEx',0)<600:
                raise ValueError('unverified market date')
            row=a.revision_review(day,data,receipts=receipts,load=load or bounded)
        except Exception as exc:
            error=type(exc).__name__
            if hasattr(exc,'code'):
                error+=' '+str(exc.code)
            return record(root,day,failure=error)
        failure='unverified_commit' if row['ref']=='main' or not row['commit_time'] else None
        return record(root,day,row,failure)
