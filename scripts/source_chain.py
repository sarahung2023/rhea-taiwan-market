"""Date/scope/rights gated A→B→C fallback, observable but never authorizes sources.
Production registry may deliberately have empty B/C tiers.
"""
from datetime import datetime,timedelta,timezone
TWN=timezone(timedelta(hours=8))
def stamp():return datetime.now(TWN).isoformat(timespec='seconds')
def choose(routes,reader,target,scope,unit,public=True):
    """Reader returns a parsed mapping with date/scope/unit/values.
    Explicit qualification required for all routes, publication requires rights.
    A stale/invalid response is a failed attempt; only first valid response retained.
    """
    attempts=[]
    for route in sorted(routes,key=lambda r:'ABC'.index(r['tier'])):
        item={'tier':route['tier'],'key':route.get('key'),'url':route['url'],'attempted_at':stamp()}
        attempts.append(item)
        if not route.get('qualified') or (public and not route.get('public_rights')):
            item.update(state='license_or_qualification_hold')
            continue
        try:
            value=reader(route)
            if not isinstance(value,dict) or (not isinstance(value.get('date'),str) or (target is not None and value['date']!=target)) or value.get('scope')!=scope or value.get('unit')!=unit or value.get('values') is None:
                raise ValueError('date/scope/unit/schema mismatch')
            item.update(state='ok',observed_at=stamp(),source_date=value.get('date'))
            return {'state':'complete' if route['tier']=='A' else 'backup_'+route['tier'].lower(),
                    'tier':route['tier'],'url':route['url'],'data':value,'attempts':attempts,
                    'research_eligible':False}
        except Exception as exc:item.update(state='failed',error=type(exc).__name__+': '+str(exc)[:250])
    return {'state':'all_qualified_sources_failed' if any(x['state']=='failed' for x in attempts) else 'no_qualified_source',
            'tier':None,'data':None,'attempts':attempts,'research_eligible':False}
