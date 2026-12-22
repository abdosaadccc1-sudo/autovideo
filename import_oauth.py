import json, glob, os
d = os.path.expanduser('~/storage/downloads')
fs = sorted(glob.glob(d + '/client_secret*.json'), key=os.path.getmtime)
assert fs, 'no client_secret file in Downloads'
j = json.load(open(fs[-1]))
k = j.get('installed') or j.get('web')
p = os.path.expanduser('~/autovideo/config.json')
c = json.load(open(p, encoding='utf-8'))
c['yt_client_id'] = k['client_id']
c['yt_client_secret'] = k['client_secret']
json.dump(c, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print('SAVED', 'installed' if 'installed' in j else 'web', len(k['client_id']), len(k['client_secret']))
