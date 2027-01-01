"""Deterministic partition of a verification suite into CI shards.

Every runner, listing and merge check calls `partition`, so a spec has exactly
one owner for a given shard count. `COSTS` holds approximate seconds for the specs
long enough to matter; any other spec costs `DEFAULT_COST`. A stale cost only
unbalances the shards. It cannot drop or duplicate a spec.
"""
DEFAULT_COST = 4
COSTS: dict[str, float] = {
    "cbmc:binary_parsers": 73,
    "cbmc:core_eh_leb128": 330,
    "cbmc:core_json_escape": 30,
    "cbmc:core_sockbuf_refcnt": 30,
    "cbmc:core_tls_provider": 30,
    "cbmc:core_tls_sessions": 60,
    "cbmc:ext": 124,
    "cbmc:ext_ffi": 124,
    "cbmc:stdlib_io_fs": 166,
    "cbmc:stdlib_native_c": 22,
    "cbmc:stdlib_posix_net_proc_c": 45,
    "cbmc:stdlib_remaining_c": 68,
    "cbmc:stdx_crypto": 76,
    "cbmc:stdx_crypto_compress_c": 35,
    "cbmc:stdx_fuzz_net_c": 130,
    "cbmc:stdx_tls_impl_c": 23,
    "llvm_smt:chir_alive2_tv": 15,
    "llvm_smt:chir_llvm_tv": 12,
    "llvm_smt:chir_top_l0_symbols": 12,
    "llvm_smt:deep_cjcj_chir_opt": 14,
    "llvm_smt:deep_cjcj_llvm_backend": 22,
    "llvm_smt:deep_gc_safepoint_abi": 14,
    "llvm_smt:deep_runtime_l0_bmc": 11,
    "llvm_smt:deep_stdlib_stdx_safety": 11,
    "llvm_smt:sema_wasm_top_l0_symbols": 12,
    "tla:compiler_chir_bchir_eval": 20,
    "tla:compiler_chir_opt_deep": 15,
    "tla:compiler_codegen_aarch64_win64": 15,
    "tla:compiler_driver_incr_graph": 16,
    "tla:compiler_frontend_lltext": 11,
    "tla:compiler_lex_parse_macro_alg": 16,
    "tla:compiler_tools": 20,
    "tla:existing": 77,
    "tla:http2_stdx": 23,
    "tla:io_uring_net": 46,
    "tla:llvm_cj_struct_gc_meta": 17,
    "tla:rt_abi_sys": 21,
    "tla:rt_eh_signal_unwind_all": 33,
    "tla:rt_loader_api": 122,
    "tla:rt_loader_darwin_macho_pe": 33,
    "tla:rt_net_all_backends": 34,
    "tla:rt_remaining_100pct": 21,
    "tla:rt_sched_mem": 27,
    "tla:rt_sched_worksteal_timer": 18,
    "tla:rt_stack_darwin_abi": 35,
    "tla:rt_sync_futex_monitor": 11,
    "tla:rt_wasm_gc": 29,
    "tla:rt_wasm_jspi_linear_mem": 10,
    "tla:rt_zgc_reloc_watermark": 35,
    "tla:rt_zgc_remset": 45,
    "tla:sched_loader": 75,
    "tla:spec_ch02_ch09_types_generics": 26,
    "tla:spec_ch14_metaprogramming": 12,
    "tla:spec_ch16_ch17_const_eval_anno": 14,
    "tla:spec_chir_llvm_wasm_refinement": 24,
    "tla:spec_cjcj_local_mode_modal": 19,
    "tla:spec_cjcj_plugin_driver_options": 24,
    "tla:spec_rt_schmon_width_iouring": 41,
    "tla:spec_rt_zgc_barriers_stackmap": 24,
    "tla:spec_stdlib_math_convert_regex": 11,
    "tla:spec_stdlib_net_io_fs_process": 10,
    "tla:spec_stdlib_swisstable_string": 26,
    "tla:spec_stdlib_time_sort_sync_pool": 17,
    "tla:spec_stdx_actors_syntax_log": 22,
    "tla:spec_stdx_http2_hpack_ws": 18,
    "tla:spec_stdx_http_timer_json_swar": 75,
    "tla:spec_tools_lsp_cjpm_incremental": 15,
    "tla:stdlib_concurrent": 40,
    "tla:stdlib_convert_reflect_rt": 15,
    "tla:stdlib_io_ref": 18,
    "tla:stdlib_math_numeric_bigint": 16,
    "tla:stdlib_overflow_argopt_db": 16,
    "tla:stdlib_reflect_random_unittest": 12,
    "tla:stdlib_regex_pool_random": 34,
    "tla:stdlib_regex_sort": 11,
    "tla:stdlib_swisstable_sync": 30,
    "tla:stdlib_sync_atomic_conc": 20,
    "tla:stdlib_time_io_fs_alg": 27,
    "tla:stdlib_utf8_string_sort": 13,
    "tla:stdx_actors_crypto_tls_x509": 14,
    "tla:stdx_http1": 16,
    "tla:stdx_protocols": 17,
    "tla:stdx_syntax_effect_serial": 21,
    "tla:sync_timer": 59,
    "tla:tools_cjpm_lsp_deep": 12,
    "tla:tools_cjpm_workspace_lock": 18,
    "tla:zgc": 132,
    "tla:zgc_alloc_mark": 10,
    "vcgen:vcgen_cjcj_frontend": 15,
    "vcgen:vcgen_runtime": 85,
    "vcgen:vcgen_stdlib": 36,
    "vcgen:vcgen_stdx": 255,
    "vcgen:vcgen_stdx_cj": 12,
}


def partition(names, count, costs=None):
    """Split `names` into `count` lists, longest spec first onto the lightest shard.

    Ties are broken by spec name and shard index, never by registry order or
    timing. Each returned list keeps the order of `names`.
    """
    names = list(names)
    if count < 1:
        raise ValueError("shard count must be positive")
    if len(set(names)) != len(names):
        raise ValueError("duplicate spec names cannot be sharded")
    costs = COSTS if costs is None else costs
    owner = {}
    load = [0.0] * count
    for name in sorted(names, key=lambda n: (-costs.get(n, DEFAULT_COST), n)):
        index = min(range(count), key=lambda i: (load[i], i))
        owner[name] = index
        load[index] += costs.get(name, DEFAULT_COST)
    return [[name for name in names if owner[name] == index] for index in range(count)]
