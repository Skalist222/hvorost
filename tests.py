import json, pathlib, runpy, subprocess, urllib.parse, uuid
p=pathlib.Path(__file__).resolve().parent
raw=(p/'xray-install').read_text().split("<<'HVOROST_PY'\n",1)[1].rsplit('\nHVOROST_PY',1)[0]
ns={'__name__':'test'}; exec(compile(raw,'embedded.py','exec'),ns)
# RFC 7748, Alice's X25519 private/public key test vector.
private=ns['encode'](bytes.fromhex('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a'))
public=ns['encode'](bytes.fromhex('8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a'))
assert ns['public_key'](private)==public
uid=str(uuid.uuid4()); sid='0123456789abcdef'
server=ns['server_config'](23356,'www.apple.com','api',uid,private,sid)
params=ns['params_from_server'](server); assert params['PUBLIC_KEY']==public
params.update(SERVER_ADDR='192.0.2.1',REMARK='Тест')
profiles=ns['profiles'](params)
for name,cfg in profiles.items():
    s=json.dumps(cfg); assert private not in s and '{{' not in s
    v=cfg['outbounds'][0]; r=v['streamSettings']['realitySettings']; fp=r['fingerprint']
    assert r.get('publicKey',r.get('password'))==public and r['shortId']==sid
    assert v['settings']['vnext'][0]['users'][0]['id']==uid
    u=urllib.parse.urlsplit(ns['uri'](params,fp)); q=urllib.parse.parse_qs(u.query)
    assert u.username==uid and u.port==23356 and u.hostname=='192.0.2.1'
    assert q['pbk']==[public] and q['fp']==[fp] and q['sid']==[sid]
    assert q['serviceName']==['api'] and q['sni']==['www.apple.com']
assert profiles['client.json']['outbounds'][0]['fragment']['packets']=='1-3'
assert 'access' not in profiles['client.json']['log']
assert profiles['client-original-ios.json']['log']['access'].startswith('/private/var/mobile/')
assert profiles['client-compatible-chrome.json']['outbounds'][0]['streamSettings']['realitySettings']['fingerprint']=='chrome'
assert 'privateKey' not in json.dumps(profiles)
subprocess.run(['bash','-n',str(p/'xray-install')],check=True)
print('PASS: X25519 RFC vector, server/client consistency, template fidelity, URI, Bash and embedded Python syntax')
