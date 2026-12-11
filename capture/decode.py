import json,urllib.parse,re,sys
cap=json.load(open(sys.argv[1]))
for c in cap:
    if c['blocked'] and c['rpcids']!='orwuxb':
        q=urllib.parse.parse_qs(c['body'])
        f=json.loads(q['f.req'][0])
        inner=json.loads(f[0][0][1])
        s=json.dumps(inner,ensure_ascii=False)
        s=re.sub(r'"[A-Za-z0-9_+/=-]{300,}"',lambda m:'"<LONG%d>"'%len(m.group(0)),s)
        print(c['rpcids'], s[:3000]); print()
