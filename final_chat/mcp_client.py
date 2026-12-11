"""The host invokes its local MCP server via stdio, never imports tool results directly."""
import json
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parent

def invoke(name,args):
    proc=subprocess.Popen([sys.executable,'-m','final_chat.mcp_server'],cwd=ROOT.parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        def exchange(request):
            raw=json.dumps(request,ensure_ascii=False).encode()
            proc.stdin.write(f'Content-Length: {len(raw)}\r\n\r\n'.encode()+raw); proc.stdin.flush()
            headers={}
            while True:
                line=proc.stdout.readline()
                if not line:raise RuntimeError('MCP server stopped')
                if line in (b'\r\n',b'\n'):break
                key,_,value=line.decode('ascii').partition(':');headers[key.lower().strip()]=value.strip()
            return json.loads(proc.stdout.read(int(headers['content-length'])))
        exchange({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':'2024-11-05','capabilities':{},'clientInfo':{'name':'med-docs-host','version':'1.0'}}})
        listed=exchange({'jsonrpc':'2.0','id':2,'method':'tools/list','params':{}})
        if name not in {x['name'] for x in listed['result']['tools']}:raise ValueError('unknown_tool')
        result=exchange({'jsonrpc':'2.0','id':3,'method':'tools/call','params':{'name':name,'arguments':args}})['result']
        if result.get('isError'):raise ValueError(result['content'][0]['text'])
        return json.loads(result['content'][0]['text'])
    finally:
        proc.terminate();proc.wait(timeout=3)
        for stream in (proc.stdin,proc.stdout,proc.stderr):
            if stream: stream.close()
