import os, signal, subprocess, sys, time

children = {}
stopping = False

def stop(*_):
    global stopping
    stopping = True
    for p in children.values():
        if p.poll() is None:
            p.terminate()

signal.signal(signal.SIGTERM, stop)
signal.signal(signal.SIGINT, stop)

children['web'] = subprocess.Popen([sys.executable, '-u', 'app.py'])
if os.environ.get('DISCORD_TOKEN', '').strip():
    children['bot'] = subprocess.Popen([sys.executable, '-u', 'bot.py'])
else:
    print('DISCORD_TOKEN nie ustawiony — uruchamiam tylko stronę. Dodaj token, aby włączyć bota.', flush=True)

while not stopping:
    for name, proc in list(children.items()):
        if proc.poll() is not None and not stopping:
            print(f'Proces {name} zakończył się (kod {proc.returncode}); ponawiam za 5 s.', flush=True)
            time.sleep(5)
            if not stopping:
                script = 'app.py' if name == 'web' else 'bot.py'
                children[name] = subprocess.Popen([sys.executable, '-u', script])
    time.sleep(2)

for p in children.values():
    try:
        p.wait(timeout=10)
    except subprocess.TimeoutExpired:
        p.kill()
