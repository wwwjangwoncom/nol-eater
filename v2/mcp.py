from .host import *

def serve():
    cache={}
    from .gates import IDS
    exposed=IDS+['plan','eval','trace_localize','cache_keys','guard']
    ready=False
    for line in sys.stdin.buffer:
        msg=None
        try:
            msg=parse(line)
            check(msg['jsonrpc']=='2.0')
            method=msg['method']
            if 'id' not in msg:continue
            params=msg.get('params',{})
            if method=='initialize':
                version=params.get('protocolVersion')
                if version not in ['2024-11-05','2025-03-26','2025-06-18','2025-11-25']:version='2025-11-25'
                result=dict(protocolVersion=version,capabilities=dict(tools={}),serverInfo=dict(name='nol',version='2.0.0-rc'))
                ready=True
            elif method=='ping':result={}
            elif not ready:raise ValueError()
            elif method=='tools/list':
                props=dict(text=dict(type='string'),expected=dict(type='string',pattern='^[a-f0-9]{64}$'))
                schema=dict(type='object',properties=props,required=['text'],additionalProperties=False)
                run_schema=dict(type='object',properties=dict(node_id=dict(type='string',enum=exposed),
                    input=dict(type='object'),expected=dict(type='string',pattern='^[a-f0-9]{64}$')),
                    required=['node_id','input'],additionalProperties=False)
                result=dict(tools=[dict(name='nol_sha',description='Hash text and verify optional expected digest',inputSchema=schema),
                    dict(name='nol_run',description='Run an offline V2 kernel and verify canonical output',inputSchema=run_schema)])
            elif method=='tools/call':
                args=params['arguments']
                check(isinstance(args,dict) and len(raw(args))<=2000000)
                name=params['name']
                if name=='nol_sha':
                    check(set(args)<={'text','expected'} and isinstance(args['text'],str))
                else:
                    check(name=='nol_run' and set(args)<={'node_id','input','expected'})
                    check(args['node_id'] in exposed and isinstance(args['input'],dict) and 'op' not in args['input'])
                environment=cache_environment()
                key=sha(enc([CACHE_SCHEMA,environment,name,args]))
                hit=key in cache
                if not hit:
                    if len(cache)>=256:cache.pop(next(iter(cache)))
                    if name=='nol_sha':candidate=call('mcp',**args)
                    else:
                        value=call(args['node_id'],**args['input'])
                        output=sha(enc(value))
                        check(args.get('expected',output)==output,'HASH_MISMATCH')
                        candidate=dict(value=value,output_sha256=output)
                    check(cache_environment()==environment,'ENVIRONMENT_CHANGED')
                    cache[key]=candidate
                check(cache_environment()==environment,'ENVIRONMENT_CHANGED')
                result=dict(content=[dict(type='text',text=enc(dict(cache[key],cache_hit=hit,cache_schema=CACHE_SCHEMA,environment_sha256=environment)))],isError=False)
            else:raise LookupError()
            out=dict(result=result)
        except Exception as e:
            code=-32700 if msg is None else -32601 if type(e)==LookupError else -32602
            out=dict(error=dict(code=code,message='HASH_MISMATCH' if str(e)=='HASH_MISMATCH' else 'Invalid request'))
        out.update(jsonrpc='2.0',id=msg.get('id') if isinstance(msg,dict) else None)
        sys.stdout.buffer.write(raw(out));sys.stdout.buffer.flush()
