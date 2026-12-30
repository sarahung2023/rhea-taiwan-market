"""Official TWSE alternate access routes verified against exact-date report values.
These are alternate access routes, not independent data sources.
"""
from urllib.parse import urlsplit,urlunsplit

ROUTES={
    '/rwd/zh/marginTrading/BFIJ3U_TREND':('mirror',),
    '/rwd/zh/fund/BFI82U':('mirror',),
    '/rwd/zh/marginTrading/MI_MARGN':('mirror','legacy'),
    '/rwd/zh/afterTrading/MI_INDEX':('legacy',),
}

def candidates(url):
    u=urlsplit(url)
    out=[url]
    if u.scheme!='https':return out
    if u.netloc=='www.tpex.org.tw' and u.path=='/www/zh-tw/insti/summary':
        return out+['https://www.tpex.org.tw/openapi/v1/tpex_3insti_summary']
    if u.netloc!='www.twse.com.tw':return out
    for route in ROUTES.get(u.path,()):
        if route=='mirror':out.append(urlunsplit(u._replace(netloc='wwwc.twse.com.tw')))
        elif route=='legacy':out.append(urlunsplit(u._replace(path='/exchangeReport/'+u.path.split('/')[-1])))
    return out

def verified(url,reader,parser):
    """reader returns payload, raw hash; parser validates date and schema, returns parsed data."""
    errors=[]
    for u in candidates(url):
        try:
            x,h=reader(u)
            return parser(x),h,u
        except Exception as e:errors.append(u+': '+str(e)[:160])
    raise ValueError(' | '.join(errors))
