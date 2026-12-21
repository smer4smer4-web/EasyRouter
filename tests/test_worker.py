from pathlib import Path
import tempfile,subprocess,shutil,os
here=Path(__file__).resolve().parent
sh=shutil.which('sh') or str(Path.home()/'.cache/codex-runtimes/codex-primary-runtime/dependencies/native/git/usr/bin/sh.exe')
env=dict(os.environ,PATH=str(Path(sh).parent)+os.pathsep+os.environ['PATH'])
script=(here.parent/'src/mini/apply.sh').read_text('utf8')
script=script.replace('/etc/init.d/firewall','reload_fw').replace('/etc/init.d/network','reload_net')
script=script.replace('cd /tmp/ermini-work','cd work').replace('cd /\n rm -rf /tmp/ermini-work','cd ..')
script=script.replace('/etc/','../etc/').replace('/tmp/ermini-result','../result')
script=script.replace('set -eu','''set -eu
chmod(){ test -f "$2"; }
cmp(){ test "$(cat "$1")" = "$(cat "$2")"; }
uci(){ :; }
df(){ echo "a b c 5000"; }
ubus(){ echo '"amneziawg"'; }
fw4(){ test "$scenario" != failure; }
reload_fw(){ :; }
reload_net(){ :; }
sleep(){ :; }
awg(){ :; }
nft(){ :; }
ip(){ if [ "$scenario" != missing ];then echo '10198: lookup 198';echo 'default dev erawg';fi; }
''')
for scenario in ['enable','disable','failure','missing','conflict']:
 with tempfile.TemporaryDirectory() as td:
  d=Path(td)
  w=d/'work'
  w.mkdir()
  c=d/'etc/config'
  c.mkdir(parents=True)
  nf=d/'etc/nftables.d/95-ermini.nft'
  nf.parent.mkdir()
  nf.write_text('old rules')
  for f in ['network','firewall']:
   (w/f).write_text('new')
   (w/('old-'+f)).write_text('old')
   (c/f).write_text('external' if scenario=='conflict' else 'old')
  if scenario!='disable':(w/'rules').write_text('new rules')
  r=subprocess.run([sh,'-eu'],input=script.encode(),env=dict(env,scenario=scenario),cwd=d,capture_output=True)
  success=scenario in ['enable','disable']
  assert (r.returncode==0)==success,r.stderr
  assert (d/'result').read_text().strip()==('ok' if success else 'conflict' if scenario=='conflict' else 'reverted')
  for f in ['network','firewall']:
   assert (c/f).read_text()==('new' if success else 'external' if scenario=='conflict' else 'old')
  assert (not nf.exists()) if scenario=='disable' else nf.read_text()==('new rules' if success else 'old rules')
  print('Worker',scenario,'OK')
