from vault import *
pending='/etc/easyui/pending16'
os.makedirs(TMP,exist_ok=True)
os.replace(pending,pending+'.working')
try:
 data=json.loads(read(pending+'.working'))
 portable=data.pop('portable')
 need(set(data)<=set(allowed('portable' if portable else 'project',True)))
 def rules():
  need(json.loads(call('/usr/libexec/easyui','rebuild16'))['ok'])
 restore({n:base64.b64decode(b) for n,b in data.items()},portable,apply=rules)
 os.unlink(pending+'.working')
 put('/etc/easyui/result16','Импорт выполнен'.encode())
 from monitor import logone
 logone('backup','Импорт выполнен')
except Exception as e:
 put('/etc/easyui/result16',('Ошибка импорта · '+type(e).__name__).encode())
 raise
