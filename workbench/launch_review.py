"""Start a private loopback Ollama instance using an already installed local model."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
import urllib.request

ROOT=Path(__file__).resolve().parent
MODEL='novel-review-local:latest'
MODELS=ROOT/'work/models'


def main():
    ollama=shutil.which('ollama')
    if not ollama or not MODELS.is_dir():
        raise SystemExit('此入口需要本地模型。无模型可直接打开 index.html 查看已保存结果。')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
    host=f'127.0.0.1:{port}'
    env=dict(os.environ,OLLAMA_HOST=host,OLLAMA_MODELS=str(MODELS),OLLAMA_NO_CLOUD='1')
    client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with (ROOT/'work/local-service.log').open('w',encoding='utf-8') as log:
        proc=subprocess.Popen([ollama,'serve'],env=env,stdout=log,stderr=log,
             creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        try:
            for _ in range(60):
                if proc.poll() is not None:
                    raise SystemExit('本地服务启动失败。请检查 work/local-service.log')
                try:
                    with client.open('http://'+host+'/api/tags',timeout=1) as response:
                        models=json.load(response)['models']
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise SystemExit('本地模型服务等待超时')
            if not any(m['name']==MODEL for m in models):
                raise SystemExit('未安装所需模型。请使用 index.html。')
            cmd=[str(ROOT/'studio.py'),'--review-port',str(port)]
            if '--headless' in sys.argv:
                cmd.append('--headless')
            import runpy
            sys.argv=cmd
            runpy.run_path(str(ROOT/'studio.py'),run_name='__main__')
        finally:
            proc.terminate()
            proc.wait(timeout=10)


if __name__=='__main__':
    try:
        main()
    except KeyboardInterrupt:
        pass
