"""Explicit contract bindings for existing, source-pinned, deterministic NOL leaf nodes.
Only these already verified node roles are available to NOL reference graphs.
The runtime never authorizes host effects, CLI models, network or test execution.
"""
BASE_PORTS={
 'primitive.order_select_text.v1':({'order': 'number', 'lower': 'string', 'equal': 'string', 'higher': 'string'}, {'outcome': 'string'}),
 'primitive.u32_compare.v1':({'left': 'number', 'right': 'number'}, {'order': 'number'}),
 'primitive.u32_increment.v1':({'value': 'number'}, {'incremented': 'number'}),
 'primitive.u32_multiply.v1':({'left': 'number', 'right': 'number'}, {'product': 'number'}),
 'agent.catalog_refresh_diff.v1':({'as_of':'epoch_ms','prior':'array','current':'array'},{'providers':'array','result_sha256':'sha256'}),
 'repo.graph_index.v1':({'files':'array'},{'status':'string','graph_sha256':'sha256','files':'array'}),
 'repo.snapshot_delta.v1':({'prior':'array','prior_sha256':'sha256','event_status':'string','events':'array'},{'status':'string','snapshot':'array','snapshot_sha256':'sha256'}),
 'build.incremental_dag.v1':({'before':'array','after':'array'},{'status':'string','incremental':'object','fresh':'object','parity':'bool'}),
 'dev.test_selection.v1':({'before':'array','after':'array','tests':'array'},{'status':'string','selected_cases':'array','unaffected_cases':'array'}),
 'qa.test_result_aggregate.v1':({'expected':'array','observed':'array'},{'totals':'object','cases':'array','evidence_summary_sha256':'sha256'}),
}
# Frozen legacy contracts bind to the known source identity as well.
BASE_PINS={
 'primitive.order_select_text.v1':('checked_primitives', 'fa49a5eeee20baa59eb0e5b11d7bd21fdb39a6a8ae508564d5197277cd5374d5'),
 'primitive.u32_compare.v1':('checked_primitives', 'fa49a5eeee20baa59eb0e5b11d7bd21fdb39a6a8ae508564d5197277cd5374d5'),
 'primitive.u32_increment.v1':('checked_primitives', 'fa49a5eeee20baa59eb0e5b11d7bd21fdb39a6a8ae508564d5197277cd5374d5'),
 'primitive.u32_multiply.v1':('checked_primitives', 'fa49a5eeee20baa59eb0e5b11d7bd21fdb39a6a8ae508564d5197277cd5374d5'),
 'agent.catalog_refresh_diff.v1':('agent_catalog_refresh','8ceff9249bc94d3eb46e9d4ec56f8ffef8eeee8ce82e8fdcfdad4ee2a3ea02e3'),
 'repo.graph_index.v1':('repo_dag','6aa69f38935a9b09adc6a5231168c26742b43686346af13979ec064fbc95a3dc'),
 'repo.snapshot_delta.v1':('repo_snapshot_delta','e8516ce0f6c62f40633f3f5edb973ddaf8254db82e354db735eac8fb55b6035c'),
 'build.incremental_dag.v1':('repo_dag','6aa69f38935a9b09adc6a5231168c26742b43686346af13979ec064fbc95a3dc'),
 'dev.test_selection.v1':('dev_test_selection','00f37328fa8fed71a0c1e9be828b4b6a4c7ffb7a11b4cbd1b19100524c03888c'),
 'qa.test_result_aggregate.v1':('launch_qa_aggregate','04850b831d0216d2471371227027725e8473520c740830b25b8e5d4c0ab1cd69'),
}
# Additional adapters were written from the actual run()/validation code of the pinned
# source. Each is bound to module name + source pin; any mismatch is refused.
# Inputs are exactly the top-level keys run() requires (all non-null there). Outputs list
# only always-present, never-null result fields (the runtime accepts a declared subset and
# checks each declared field's exact type).
ADAPTERS={
 'rust.module_file_graph.v1':('rust_module_graph','e3c88b7bea50471ce3c89a8e7380018a65d0223c070f89ab40d139c9a6e95298',
  {'observations':'array','roots':'array','configuration':'object'},
  {'status':'string','graph':'object','graph_sha256':'sha256','full_semantic_impact_status':'string'}),
 'rust.module_impact.v1':('rust_module_graph','e3c88b7bea50471ce3c89a8e7380018a65d0223c070f89ab40d139c9a6e95298',
  {'before':'object','after':'object'},
  {'status':'string','coverage_known':'bool','known_affected':'array','safe_affected':'array','unchanged':'array','impact_sha256':'sha256','full_semantic_impact_status':'string'}),
 'task.eta_progress.v1':('launch_eta_progress','39219869ce02223cbc6df233b50e5897c02281b26d61c2b94a3645f82f60aeb6',
  {'stages':'array'},
  {'status':'string','stage_count':'number','progress_basis_points':'number','stages':'array','result_sha256':'sha256'}),
 'launch.post_monitor.v1':('launch_phase2b','688ad220df6b97472b8b840ad51a8fa2cf9b56941ec33bf1b118b10a53429b8b',
  {'previous':'object','current':'object'},
  {'status':'string','elapsed_ms':'number','should_report':'bool','observations_incomplete':'bool','scheduled':'bool','result_sha256':'sha256'}),
 'search.snapshot_query.v1':('search_snapshot_query','ab715d20823873535e70e5ddf6c6a280f9cbea28d76f91076a60651d2e9fa5bc',
  {'files':'array','query':'string'},
  {'matches':'array','files':'number','snapshot_id':'sha256','candidate_snapshot':'bool','live_complete':'bool','freshness':'string','version':'number'}),
}
# Reviewed and not expressible by non-null exact input types.
UNSUPPORTED={
 'launch.preflight_check.v1':'nullable_input_logged_in_account_verified',
 'launch.channel_capability_check.v1':'nullable_inputs_not_expressible',
 'repo.checkout_integrity.v1':'nullable_inputs_not_expressible',
 'meta.repeat_detect_nudge.v1':'nullable_input_existing_node',
}
PORTS={**BASE_PORTS,**{k:(v[2],v[3]) for k,v in ADAPTERS.items()}}
def _bound(node,entry):
    module,pin=entry
    if node in ADAPTERS:
        name,expected,_,_=ADAPTERS[node]
        return getattr(module,'__name__',None)==name and pin==expected and node in module.IDS
    name,expected=BASE_PINS[node]
    return getattr(module,'__name__',None)==name and pin==expected and node in module.IDS
def catalog(registry):
    result={}
    if set(PORTS)-set(registry):raise ValueError('reference_node_unavailable')
    for node in sorted(registry):
        if node not in PORTS:continue
        inputs,outputs=PORTS[node]
        if not _bound(node,registry[node]):raise ValueError('reference_registry_mismatch')
        result[node]={'version':'1.0.0','source_sha256':registry[node][1],'effect':'pure_det','inputs':dict(inputs),'outputs':dict(outputs)}
    return result
def inventory(registry):
    """Classify every discovered registered ID without executing any node."""
    rows={}
    for node in sorted(registry):
        module,pin=registry[node]
        if node in PORTS:
            ok=_bound(node,registry[node])
            rows[node]={'status':'ELIGIBLE' if ok else 'HOLD','reason':'source_pin_bound_typed_contract' if ok else 'identity_or_pin_mismatch','source_sha256':pin}
        elif node in UNSUPPORTED:
            rows[node]={'status':'UNSUPPORTED','reason':UNSUPPORTED[node],'source_sha256':pin}
        else:
            # The descriptor is part of the already verified registry source, not a
            # user-supplied authority. It classifies; it never authorizes execution.
            try:meta=module.describe(node)
            except (AttributeError,TypeError,ValueError,KeyError):meta={}
            caps=meta.get('capabilities',{}) if isinstance(meta,dict) else {}
            if isinstance(caps,dict) and any(value is True for value in caps.values()):
                rows[node]={'status':'UNSUPPORTED','reason':'declared_effect_capability_excludes_pure_graph','source_sha256':pin}
            else:
                reason='no_reviewed_source_pin_bound_adapter'
                if isinstance(meta,dict) and meta.get('execution_mode')=='plan_only':reason='plan_only_no_reviewed_typed_contract'
                rows[node]={'status':'HOLD','reason':reason,'source_sha256':pin}
    for node in PORTS:
        if node not in registry:rows[node]={'status':'HOLD','reason':'registered_node_missing','source_sha256':None}
    counts={"ELIGIBLE":0,"UNSUPPORTED":0,"HOLD":0}
    for row in rows.values():counts[row['status']]=counts.get(row['status'],0)+1
    return {'nodes':rows,'counts':dict(sorted(counts.items())),'discovered':len(registry)}
