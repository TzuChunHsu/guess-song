
import json,urllib.request,urllib.parse,time,sys
part=int(sys.argv[1]);Q=json.load(open('ask.json'))
def get(u):
    for i in range(5):
        time.sleep(3.2)
        try:return json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=30))['results']
        except Exception as e:print(e,u);time.sleep(20*(i+1))
    return None
out={}
for k,t in Q[part::16]:
    n='&limit=200' if k[0]=='a' else '&limit=12'
    r=get('https://itunes.apple.com/search?term='+urllib.parse.quote(t)+'&country=TW&media=music&entity=song'+n)
    out.setdefault(k,[]).extend([[x['trackName'],x['artistName'],x.get('collectionName',''),x.get('releaseDate','')[:4],x['trackId']] for x in r or [] if x.get('previewUrl')])
    if r is None:print('FAILED',k)
json.dump(out,open(f'ans-{part}.json','w'),ensure_ascii=False)
