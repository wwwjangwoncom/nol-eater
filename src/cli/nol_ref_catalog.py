"""Explicit contract bindings for existing, source-pinned, deterministic NOL leaf nodes.
Only these already verified node roles are available to NOL reference graphs.
The runtime never authorizes host effects, CLI models, network or test execution.
"""
PORTS={
 'agent.catalog_refresh_diff.v1':({'as_of':'epoch_ms','prior':'array','current':'array'},{'providers':'array','result_sha256':'sha256'}),
 'repo.graph_index.v1':({'files':'array'},{'status':'string','graph_sha256':'sha256','files':'array'}),
 'repo.snapshot_delta.v1':({'prior':'array','prior_sha256':'sha256','event_status':'string','events':'array'},{'status':'string','snapshot':'array','snapshot_sha256':'sha256'}),
 'build.incremental_dag.v1':({'before':'array','after':'array'},{'status':'string','incremental':'object','fresh':'object','parity':'bool'}),
 'dev.test_selection.v1':({'before':'array','after':'array','tests':'array'},{'status':'string','selected_cases':'array','unaffected_cases':'array'}),
 'qa.test_result_aggregate.v1':({'expected':'array','observed':'array'},{'totals':'object','cases':'array','evidence_summary_sha256':'sha256'}),
}
def catalog(registry):
    result={}
    for node,(inputs,outputs) in PORTS.items():
        if node not in registry:raise ValueError('reference_node_unavailable')
        module,pin=registry[node]
        if node not in module.IDS:raise ValueError('reference_registry_mismatch')
        result[node]={'version':'1.0.0','source_sha256':pin,'effect':'pure_det','inputs':dict(inputs),'outputs':dict(outputs)}
    return result
