"""Version-pinned, detachable one-level child graph references; never flatten.
A child graph is validated against the base locked node catalog only. Parent nodes
reference its immutable graph SHA and port contract; execution delegates to the
same ref runtime, preserving every internal alias and receipt.
"""
import json,re,time
from .nol_ref_parser import compile_source,format_graph,canonical,digest,NolDiagnostic
from .nol_ref_runtime import run_graph,RefCache
class GraphRegistry:
    def __init__(self,base_catalog,execute_node):
        self._base=json.loads(canonical(base_catalog));self._runner=execute_node
        self._refs={};self._cache=RefCache()
    def attach(self,child,version='1.0.0'):
        g=compile_source(format_graph(child),self._base)
        if g!=child:raise NolDiagnostic('E_GRAPH','child graph verification failed')
        if not re.fullmatch(r'[a-z][a-z0-9_]{0,63}',g['name']) or not re.fullmatch(r'1\.[0-9]+\.[0-9]+',version):
            raise NolDiagnostic('E_NAME','child reference name or version invalid')
        nid='graph.'+g['name']+'.v1'
        outputs={}
        for label,source in g['outputs'].items():
            a,port=source.split('.',1);outputs[label]=self._base[g['nodes'][a]['node_id']]['outputs'][port]
        spec={'version':version,'source_sha256':g['graph_sha256'],'effect':'pure_det','inputs':g['inputs'],'outputs':outputs}
        locked={'spec':spec,'graph':g}
        if nid in self._refs and self._refs[nid]!=locked:raise NolDiagnostic('E_GRAPH','detach older graph reference before attach')
        if nid in self._base:raise NolDiagnostic('E_GRAPH','graph reference collides with registered node')
        self._refs[nid]=json.loads(canonical(locked))
        return {'node_id':nid,'version':version,'source_sha256':g['graph_sha256'],'input_ports':spec['inputs'],'output_ports':outputs}
    def detach(self,node_id):
        if node_id not in self._refs:raise NolDiagnostic('E_UNKNOWN_NODE','graph reference not attached')
        ref=self._refs.pop(node_id)
        return {'node_id':node_id,'version':ref['spec']['version'],'source_sha256':ref['graph']['graph_sha256'],'status':'DETACHED_REFERENCE_ONLY'}
    def catalog(self):
        return json.loads(canonical({**self._base,**{k:v['spec'] for k,v in self._refs.items()}}))
    def execute(self,node_id,payload):
        if node_id in self._base:return self._runner(node_id,payload)
        if node_id not in self._refs:raise NolDiagnostic('E_UNKNOWN_NODE','graph reference not attached')
        ref=self._refs[node_id];t=time.perf_counter()
        child=run_graph(ref['graph'],payload,self._base,self._runner,cache=self._cache)
        return {'node_id':node_id,'result':{'type':'object','value':child['outputs']},'result_sha256':child['output_sha256'],'duration_ms':(time.perf_counter()-t)*1000,'extra_llm_calls':0,'nested_graph_receipt':child,'backend':'nol-reference-graph'}
