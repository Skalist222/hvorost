import base64, copy, ipaddress, json, os, pathlib, re, secrets, socket, subprocess, sys, tempfile, time, urllib.parse, uuid

XRAY = '/usr/local/bin/xray'
CONFIG = pathlib.Path('/usr/local/etc/xray/config.json')
OUT = pathlib.Path('/root/xray-client/v2')

def run(args, **kw):
    return subprocess.run(args, check=True, **kw)

def encode(b):
    return base64.urlsafe_b64encode(b).decode().rstrip('=')

def decode(s):
    if not re.fullmatch(r'[A-Za-z0-9_-]{43}', s):
        raise ValueError('Invalid X25519 key format')
    return base64.urlsafe_b64decode(s + '=')

def public_key(private):
    # RFC 8410 PKCS#8 and SubjectPublicKeyInfo for X25519.
    der = bytes.fromhex('302e020100300506032b656e04220420') + decode(private)
    pub = run(['openssl','pkey','-inform','DER','-pubout','-outform','DER'], input=der, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout
    prefix = bytes.fromhex('302a300506032b656e032100')
    if not pub.startswith(prefix) or len(pub) != len(prefix)+32:
        raise ValueError('Unexpected X25519 public key format')
    return encode(pub[-32:])

def fill(obj, values):
    if isinstance(obj, dict): return {k:fill(v,values) for k,v in obj.items()}
    if isinstance(obj, list): return [fill(v,values) for v in obj]
    if isinstance(obj, str):
        return re.sub(r'\{\{([A-Z_]+)\}\}', lambda m: str(values[m[1]]), obj)
    return obj

def write_json(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+'\n')

def server_config(port, sni, service, uid, private, sid):
    cfg = fill(SERVER_TEMPLATE, dict(UUID=uid, PRIVATE_KEY=private, SHORT_ID=sid, SNI=sni, SERVICE_NAME=service))
    cfg['inbounds'][0]['port'] = port
    return cfg

def params_from_server(cfg):
    candidates = [i for i in cfg['inbounds'] if i.get('protocol')=='vless' and i.get('streamSettings',{}).get('security')=='reality' and i['streamSettings'].get('network')=='grpc']
    if len(candidates)!=1: raise ValueError('Expected exactly one VLESS/gRPC/REALITY inbound')
    i = candidates[0]; stream=i['streamSettings']; r=stream['realitySettings']; g=stream['grpcSettings']
    if g.get('multiMode',False): raise ValueError('Existing server is not gRPC gun/single mode')
    clients=i['settings']['clients']
    if len(clients)!=1: raise ValueError('Expected exactly one existing client; no changes made')
    if clients[0].get('flow',''): raise ValueError('Existing client has nonempty flow')
    uid=str(uuid.UUID(clients[0]['id']))
    sid=next((x for x in r['shortIds'] if x),None)
    if not sid or not re.fullmatch(r'(?:[0-9a-fA-F]{2}){1,8}',sid): raise ValueError('No valid nonempty shortId')
    sni=r['serverNames'][0]
    if not sni or '*' in sni: raise ValueError('Explicit serverName required')
    return dict(PORT=i['port'], SNI=sni, SERVICE_NAME=g['serviceName'], UUID=uid, PUBLIC_KEY=public_key(r['privateKey']), SHORT_ID=sid)

def profiles(p):
    original=fill(CLIENT_TEMPLATE,p)
    original['outbounds'][0]['settings']['vnext'][0]['port']=p['PORT']
    portable=copy.deepcopy(original); portable['log'].pop('access')
    compatible=copy.deepcopy(portable)
    outbound=compatible['outbounds'][0]; outbound.pop('fragment')
    grpc=outbound['streamSettings']['grpcSettings']; grpc['multiMode']=grpc.pop('mode')
    compatible['log']['loglevel']='warning'
    rules=compatible['routing']['rules']
    rules[0]['domain']=['domain:oneme.ru','domain:max.ru']
    rules[2]['domain']=['domain:avito.st','domain:yandex.com','domain:yandex.net']+[x.replace('—','--') for x in rules[2]['domain'][3:]]
    chrome=copy.deepcopy(compatible); chrome['outbounds'][0]['streamSettings']['realitySettings']['fingerprint']='chrome'
    modern=copy.deepcopy(chrome)
    reality=modern['outbounds'][0]['streamSettings']['realitySettings']; reality['password']=reality.pop('publicKey')
    return {'client-original-ios.json':original,'client.json':portable,'client-compatible-edge.json':compatible,'client-compatible-chrome.json':chrome,'client-modern-chrome.json':modern}

def uri(p, fp):
    q=dict(encryption='none',security='reality',type='grpc',sni=p['SNI'],fp=fp,pbk=p['PUBLIC_KEY'],sid=p['SHORT_ID'],serviceName=p['SERVICE_NAME'],mode='gun')
    return 'vless://{}@{}:{}?{}#{}'.format(p['UUID'],p['SERVER_ADDR'],p['PORT'],urllib.parse.urlencode(q),urllib.parse.quote(p['REMARK'],safe=''))

def addr():
    a=os.environ.get('SERVER_ADDR') or run(['curl','-4fsS','--connect-timeout','5','--max-time','12','https://api.ipify.org'],stdout=subprocess.PIPE,text=True).stdout.strip()
    try: ipaddress.IPv4Address(a)
    except ValueError:
        if len(a)>253 or '.' not in a or not all(re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?',x) for x in a.split('.')): raise ValueError('SERVER_ADDR must be IPv4 or hostname')
    return a

def local_test(profile, tmp, name):
    test=copy.deepcopy(profile)
    test['log']={'loglevel':'debug'}
    test['outbounds'][0]['settings']['vnext'][0]['address']='127.0.0.1'
    test['inbounds']=test['inbounds'][:1]
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
    test['inbounds'][0]['port']=port
    # Force the HTTPS probe through VLESS, not a direct routing exception.
    test['routing']['rules'].insert(0,{'type':'field','inboundTag':['socks'],'outboundTag':'proxy'})
    path=tmp/(name+'.test.json'); write_json(path,test)
    log=OUT/(name+'.log')
    with log.open('wb') as f:
        validation=subprocess.run([XRAY,'run','-test','-config',str(OUT/name)],stdout=f,stderr=subprocess.STDOUT)
        if validation.returncode: return False,'exported config validation failed'
        validation=subprocess.run([XRAY,'run','-test','-config',str(path)],stdout=f,stderr=subprocess.STDOUT)
        if validation.returncode: return False,'config validation failed'
        process=subprocess.Popen([XRAY,'run','-config',str(path)],stdout=f,stderr=subprocess.STDOUT)
        try:
            for _ in range(50):
                if process.poll() is not None: return False,'client exited'
                try:
                    with socket.create_connection(('127.0.0.1',port),timeout=.2): break
                except OSError: time.sleep(.1)
            else: return False,'SOCKS listener not ready'
            result=subprocess.run(['curl','--noproxy','','--proxy',f'socks5h://127.0.0.1:{port}','-fsS','--connect-timeout','8','--max-time','20','-o','/dev/null','-w','%{http_code}',os.environ['TEST_URL']],stdout=subprocess.PIPE,stderr=f,text=True)
            code=result.stdout.strip()
            return result.returncode==0 and code.startswith('2'),f'curl exit={result.returncode}, HTTP={code}'
        finally:
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=4)
                except subprocess.TimeoutExpired: process.kill(); process.wait()

def main(mode):
    probe=urllib.parse.urlparse(os.environ['TEST_URL'])
    if probe.scheme!='https' or not probe.hostname: raise ValueError('TEST_URL must be an HTTPS URL')
    with tempfile.TemporaryDirectory(prefix='hvorost-') as d:
        tmp=pathlib.Path(d)
        server_addr=addr()
        if mode=='install':
            private=encode(secrets.token_bytes(32))
            cfg=server_config(int(os.environ['PORT']),os.environ['SNI'],os.environ['SERVICE_NAME'],str(uuid.uuid4()),private,secrets.token_hex(8))
            candidate=tmp/'server.json'; write_json(candidate,cfg)
            run([XRAY,'run','-test','-config',str(candidate)])
            # Keep installer-created owner/group and allow only the service user to read.
            user=run(['systemctl','show','-p','User','--value','xray.service'],stdout=subprocess.PIPE,text=True).stdout.strip() or 'root'
            import pwd, grp
            u=pwd.getpwnam(user)
            group=run(['systemctl','show','-p','Group','--value','xray.service'],stdout=subprocess.PIPE,text=True).stdout.strip()
            gid=grp.getgrnam(group).gr_gid if group else u.pw_gid
            with CONFIG.open('w') as f: f.write(candidate.read_text())
            os.chown(CONFIG,0,gid); CONFIG.chmod(0o640 if user!='root' else 0o600)
            run(['systemctl','enable','xray.service']); run(['systemctl','restart','xray.service'])
        else:
            print('[+] Existing installation: no changes to server config, keys, version or firewall',flush=True)
            cfg=json.loads(CONFIG.read_text())
        p=params_from_server(cfg); p.update(SERVER_ADDR=server_addr,REMARK=os.environ['REMARK'])
        run(['systemctl','is-active','--quiet','xray.service'])
        time.sleep(1)
        listeners=run(['ss','-H','-ltn','sport','=',f':{p["PORT"]}'],stdout=subprocess.PIPE,text=True).stdout
        if not listeners.strip(): raise RuntimeError('No listening TCP socket')
        if mode=='install' and pathlib.Path('/usr/sbin/ufw').exists():
            ufw=run(['ufw','status'],stdout=subprocess.PIPE,text=True).stdout
            if ufw.startswith('Status: active'): run(['ufw','allow',f'{p["PORT"]}/tcp'])
        OUT.mkdir(mode=0o700,parents=True,exist_ok=True); OUT.chmod(0o700)
        for name in ['client-selected.json','vless.txt','qr.png','status.json']:
            (OUT/name).unlink(missing_ok=True)
        all_profiles=profiles(p)
        for name,profile in all_profiles.items(): write_json(OUT/name,profile)
        print('[+] Checking public HTTPS access from VPS',flush=True)
        direct=subprocess.run(['curl','--noproxy','*','-fsS','--max-time','15','-o','/dev/null',os.environ['TEST_URL']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0
        print('[+] Direct HTTPS: '+('OK' if direct else 'FAIL'),flush=True)
        results={}; selected=None
        for name in ('client.json','client-compatible-edge.json','client-compatible-chrome.json','client-modern-chrome.json'):
            ok,detail=local_test(all_profiles[name],tmp,name)
            results[name]={'ok':ok,'detail':detail}
            print(f'[{"OK" if ok else "FAIL"}] {name}: {detail}',flush=True)
            if ok and selected is None: selected=name
        status={'local_https_ok':selected is not None,'direct_https_ok':direct,'selected':selected,'tests':results,'external_client_tested':False}
        write_json(OUT/'status.json',status)
        with (OUT/'server.log').open('wb') as f:
            subprocess.run(['journalctl','-u','xray.service','-n','80','--no-pager'],stdout=f,stderr=subprocess.STDOUT)
        print(f'[+] Export directory: {OUT}',flush=True)
        if selected is None:
            print('[!] No profile passed local HTTPS. No selected QR emitted. See status.json and *.log.',file=sys.stderr)
            return 1
        write_json(OUT/'client-selected.json',all_profiles[selected])
        fp=all_profiles[selected]['outbounds'][0]['streamSettings']['realitySettings']['fingerprint']
        link=uri(p,fp); (OUT/'vless.txt').write_text(link+'\n')
        run(['qrencode','-t','PNG','-s','8','-o',str(OUT/'qr.png')],input=link,text=True)
        print(f'[+] Local HTTPS passed: {selected} (fingerprint={fp})\nExternal/HAPP connectivity NOT verified.\n{link}',flush=True)
        run(['qrencode','-t','ANSIUTF8'],input=link,text=True)
        print(f'Allow inbound TCP {p["PORT"]} in provider firewall if needed. Keep exports private.')
        return 0

if __name__=='__main__':
    try: sys.exit(main(sys.argv[1]))
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError) as e:
        print(f'[!] {type(e).__name__}: {e}',file=sys.stderr); sys.exit(1)
