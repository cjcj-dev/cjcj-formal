#!/usr/bin/env python3
"""Unified runner for all cjcj-formal verification suites.

Suites:
  1. TLA+ (BFS + TLC):
       - tla/existing/verify_formal.py
       - tla/zgc/bfs_zgc.py
       - tla/sched_loader/bfs_sched_loader.py
       - tla/wasm_tls/bfs_wasm_tls.py
       - TLC across all discovered `tla/**/*.tla` + `.cfg` pairs via `tlc` or
         Java and `TLC_JAR` / `TLA2TOOLS_JAR` (`--require-tlc` makes TLC mandatory)
  2. CBMC:
       - cbmc/run_cbmc.py (`--require-cbmc` to make CBMC mandatory)
  3. LLVM / SMT and source VCGen:
       - vcgen/*/run.py (source roots via environment)
       - llvm_smt/run_alive2.py (`--require-alive2` to make Alive2 mandatory)
  4. Cross-Repo ABI Matrix & Source Anchors:
       - abi_matrix/check_abi_6repos.py
       - scripts/check_source_anchors.py

usage: verify_all.py [--rt DIR] [--cjcj DIR] [--stdlib DIR] [--stdx DIR]
                     [--tools DIR] [--llvm DIR] [--require-tlc] [--require-cbmc]
                     [--require-alive2] [--require-all-repos] [--suite SUITE] [-v]
exit:  0 all executed suites pass, 1 on any failure
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.append(str(ROOT))
from cbmc.run_cbmc import HARNESSES  # noqa: E402
from check_source_anchors import PAIRED_SUITES, SIBLING_PROBES  # noqa: E402
from shards import partition  # noqa: E402
from stdlib_layout import witness_root  # noqa: E402
from tlc_runner import Status, check_tlc  # noqa: E402

BFS_SCRIPTS = [
    ("tla:existing", ROOT / "tla/existing/verify_formal.py"),
    ("tla:zgc", ROOT / "tla/zgc/bfs_zgc.py"),
    ("tla:sched_loader", ROOT / "tla/sched_loader/bfs_sched_loader.py"),
    ("tla:wasm_tls", ROOT / "tla/wasm_tls/bfs_wasm_tls.py"),
    ("tla:sync_timer", ROOT / "tla/sync_timer/bfs_sync_timer.py"),
    ("tla:zgc_alloc_mark", ROOT / "tla/zgc_alloc_mark/bfs_zgc_alloc_mark.py"),
    ("tla:io_uring_net", ROOT / "tla/io_uring_net/bfs_io_uring_net.py"),
    ("tla:stdlib_concurrent", ROOT / "tla/stdlib_concurrent/bfs_stdlib_concurrent.py"),
    ("tla:http2_stdx", ROOT / "tla/http2_stdx/bfs_http2_stdx.py"),
    ("tla:eh_signal", ROOT / "tla/eh_signal/bfs_eh_signal.py"),
    ("tla:compiler_tools", ROOT / "tla/compiler_tools/bfs_compiler_tools.py"),
    ("tla:rt_sched_mem", ROOT / "tla/rt_sched_mem/bfs_rt_sched_mem.py"),
    ("tla:rt_zgc_remset", ROOT / "tla/rt_zgc_remset/bfs_rt_zgc_remset.py"),
    ("tla:rt_loader_api", ROOT / "tla/rt_loader_api/bfs_rt_loader_api.py"),
    ("tla:rt_wasm_gc", ROOT / "tla/rt_wasm_gc/bfs_rt_wasm_gc.py"),
    ("tla:compiler_pipeline", ROOT / "tla/compiler_pipeline/bfs_compiler_pipeline.py"),
    ("tla:compiler_front_cjo", ROOT / "tla/compiler_front_cjo/bfs_compiler_front_cjo.py"),
    ("tla:rt_abi_sys", ROOT / "tla/rt_abi_sys/bfs_rt_abi_sys.py"),
    ("tla:stdlib_collections", ROOT / "tla/stdlib_collections/bfs_stdlib_collections.py"),
    ("tla:cjpm_resolver", ROOT / "tla/cjpm_resolver/bfs_cjpm_resolver.py"),
    ("tla:stdx_actors_encoding", ROOT / "tla/stdx_actors_encoding/bfs_stdx_actors_encoding.py"),
    ("tla:stdx_protocols", ROOT / "tla/stdx_protocols/bfs_stdx_protocols.py"),
    ("tla:stdx_http1", ROOT / "tla/stdx_http1/bfs_stdx_http1.py"),
    ("tla:stdlib_io_ref", ROOT / "tla/stdlib_io_ref/bfs_stdlib_io_ref.py"),
    ("tla:stdlib_net_process_time", ROOT / "tla/stdlib_net_process_time/bfs_stdlib_net_process_time.py"),
    ("tla:stdlib_regex_sort", ROOT / "tla/stdlib_regex_sort/bfs_stdlib_regex_sort.py"),
    ("tla:stdx_encoding_compress", ROOT / "tla/stdx_encoding_compress/bfs_stdx_encoding_compress.py"),
    ("tla:tools_lsp_lint_fmt", ROOT / "tla/tools_lsp_lint_fmt/bfs_tools_lsp_lint_fmt.py"),
    ("tla:stdlib_binary_convert_math", ROOT / "tla/stdlib_binary_convert_math/bfs_stdlib_binary_convert_math.py"),
    ("tla:stdx_log_serialization_effect", ROOT / "tla/stdx_log_serialization_effect/bfs_stdx_log_serialization_effect.py"),
    ("tla:tools_cjlint_cjfmt", ROOT / "tla/tools_cjlint_cjfmt/bfs_tools_cjlint_cjfmt.py"),
    ("tla:stdlib_overflow_argopt_db", ROOT / "tla/stdlib_overflow_argopt_db/bfs_stdlib_overflow_argopt_db.py"),
    ("tla:stdx_syntax_intern_crypto", ROOT / "tla/stdx_syntax_intern_crypto/bfs_stdx_syntax_intern_crypto.py"),
    ("tla:tools_prof_trace_compat", ROOT / "tla/tools_prof_trace_compat/bfs_tools_prof_trace_compat.py"),
    ("tla:stdlib_reflect_random_unittest", ROOT / "tla/stdlib_reflect_random_unittest/bfs_stdlib_reflect_random_unittest.py"),
    ("tla:stdx_fuzz_contract_loader", ROOT / "tla/stdx_fuzz_contract_loader/bfs_stdx_fuzz_contract_loader.py"),
    ("tla:rt_stack_darwin_abi", ROOT / "tla/rt_stack_darwin_abi/run_rt_stack_darwin_abi.py"),
    ("tla:rt_net_all_backends", ROOT / "tla/rt_net_all_backends/run_rt_net_all_backends.py"),
    ("tla:rt_zgc_reloc_watermark", ROOT / "tla/rt_zgc_reloc_watermark/run_rt_zgc_reloc_watermark.py"),
    ("tla:rt_loader_darwin_macho_pe", ROOT / "tla/rt_loader_darwin_macho_pe/run_rt_loader_darwin_macho_pe.py"),
    ("tla:rt_eh_signal_unwind_all", ROOT / "tla/rt_eh_signal_unwind_all/run_rt_eh_signal_unwind_all.py"),
    ("tla:stdlib_swisstable_sync", ROOT / "tla/stdlib_swisstable_sync/run_stdlib_swisstable_sync.py"),
    ("tla:stdlib_math_numeric_bigint", ROOT / "tla/stdlib_math_numeric_bigint/run_stdlib_math_numeric_bigint.py"),
    ("tla:stdlib_time_io_fs_alg", ROOT / "tla/stdlib_time_io_fs_alg/run_stdlib_time_io_fs_alg.py"),
    ("tla:stdlib_utf8_string_sort", ROOT / "tla/stdlib_utf8_string_sort/run_stdlib_utf8_string_sort.py"),
    ("tla:stdlib_regex_pool_random", ROOT / "tla/stdlib_regex_pool_random/run_stdlib_regex_pool_random.py"),
    ("tla:stdx_http2_hpack_deep", ROOT / "tla/stdx_http2_hpack_deep/run_stdx_http2_hpack_deep.py"),
    ("tla:stdx_json_url_ser", ROOT / "tla/stdx_json_url_ser/run_stdx_json_url_ser.py"),
    ("tla:stdx_compress_hex_base64", ROOT / "tla/stdx_compress_hex_base64/run_stdx_compress_hex_base64.py"),
    ("tla:stdx_actors_tls_state", ROOT / "tla/stdx_actors_tls_state/run_stdx_actors_tls_state.py"),
    ("tla:compiler_lex_parse_macro_alg", ROOT / "tla/compiler_lex_parse_macro_alg/run_compiler_lex_parse_macro_alg.py"),
    ("tla:compiler_driver_incr_graph", ROOT / "tla/compiler_driver_incr_graph/run_compiler_driver_incr_graph.py"),
    ("tla:rt_sync_futex_monitor", ROOT / "tla/rt_sync_futex_monitor/run_rt_sync_futex_monitor.py"),
    ("tla:rt_sched_worksteal_timer", ROOT / "tla/rt_sched_worksteal_timer/run_rt_sched_worksteal_timer.py"),
    ("tla:compiler_codegen_x86_64_barrier", ROOT / "tla/compiler_codegen_x86_64_barrier/run_compiler_codegen_x86_64_barrier.py"),
    ("tla:compiler_sema_init_vis_extend", ROOT / "tla/compiler_sema_init_vis_extend/run_compiler_sema_init_vis_extend.py"),
    ("tla:stdx_http1_ws_deep", ROOT / "tla/stdx_http1_ws_deep/run_stdx_http1_ws_deep.py"),
    ("tla:tools_cjpm_lsp_deep", ROOT / "tla/tools_cjpm_lsp_deep/run_tools_cjpm_lsp_deep.py"),
    ("tla:rt_zgc_mem_page_alloc", ROOT / "tla/rt_zgc_mem_page_alloc/run_rt_zgc_mem_page_alloc.py"),
    ("tla:compiler_runtime_vtable_apply", ROOT / "tla/compiler_runtime_vtable_apply/run_compiler_runtime_vtable_apply.py"),
    ("tla:stdlib_sql_argopt_unittest", ROOT / "tla/stdlib_sql_argopt_unittest/run_stdlib_sql_argopt_unittest.py"),
    ("tla:stdx_crypto_digest_mac", ROOT / "tla/stdx_crypto_digest_mac/run_stdx_crypto_digest_mac.py"),
    ("tla:stdx_http_cookie_header", ROOT / "tla/stdx_http_cookie_header/run_stdx_http_cookie_header.py"),
    ("tla:stdlib_deque_list_tree", ROOT / "tla/stdlib_deque_list_tree/run_stdlib_deque_list_tree.py"),
    ("tla:stdlib_format_math_sb", ROOT / "tla/stdlib_format_math_sb/run_stdlib_format_math_sb.py"),
    ("tla:tools_fmt_lint_cov_prof", ROOT / "tla/tools_fmt_lint_cov_prof/run_tools_fmt_lint_cov_prof.py"),
    ("tla:compiler_mangle_when_ast", ROOT / "tla/compiler_mangle_when_ast/run_compiler_mangle_when_ast.py"),
    ("tla:compiler_incr_driver_opt", ROOT / "tla/compiler_incr_driver_opt/run_compiler_incr_driver_opt.py"),
    ("tla:compiler_chir_opt_deep", ROOT / "tla/compiler_chir_opt_deep/run_compiler_chir_opt_deep.py"),
    ("tla:compiler_lex_parse_deep", ROOT / "tla/compiler_lex_parse_deep/run_compiler_lex_parse_deep.py"),
    ("tla:rt_obj_diag_sys_deep", ROOT / "tla/rt_obj_diag_sys_deep/run_rt_obj_diag_sys_deep.py"),
    ("tla:stdlib_sort_unicode_binary", ROOT / "tla/stdlib_sort_unicode_binary/run_stdlib_sort_unicode_binary.py"),
    ("tla:stdx_syntax_effect_serial", ROOT / "tla/stdx_syntax_effect_serial/run_stdx_syntax_effect_serial.py"),
    ("tla:tools_trace_head_compat", ROOT / "tla/tools_trace_head_compat/run_tools_trace_head_compat.py"),
    ("tla:stdlib_fs_io_net_proc", ROOT / "tla/stdlib_fs_io_net_proc/run_stdlib_fs_io_net_proc.py"),
    ("tla:llvm_zgc_statepoint_deep", ROOT / "tla/llvm_zgc_statepoint_deep/run_llvm_zgc_statepoint_deep.py"),
    ("tla:compiler_chir_translate_wasm", ROOT / "tla/compiler_chir_translate_wasm/run_compiler_chir_translate_wasm.py"),
    ("tla:compiler_ffi_meta_plugin", ROOT / "tla/compiler_ffi_meta_plugin/run_compiler_ffi_meta_plugin.py"),
    ("tla:compiler_frontend_lltext", ROOT / "tla/compiler_frontend_lltext/run_compiler_frontend_lltext.py"),
    ("tla:stdlib_convert_reflect_rt", ROOT / "tla/stdlib_convert_reflect_rt/run_stdlib_convert_reflect_rt.py"),
    ("tla:stdx_syntax_aspect_dynload", ROOT / "tla/stdx_syntax_aspect_dynload/run_stdx_syntax_aspect_dynload.py"),
    ("tla:rt_api_mem_asm_deep", ROOT / "tla/rt_api_mem_asm_deep/run_rt_api_mem_asm_deep.py"),
    ("tla:llvm_cj_struct_gc_meta", ROOT / "tla/llvm_cj_struct_gc_meta/run_llvm_cj_struct_gc_meta.py"),
    ("tla:compiler_sema_generics_coherence", ROOT / "tla/compiler_sema_generics_coherence/run_compiler_sema_generics_coherence.py"),
    ("tla:rt_zgc_relocate_mark_race", ROOT / "tla/rt_zgc_relocate_mark_race/run_rt_zgc_relocate_mark_race.py"),
    ("tla:compiler_chir_bchir_eval", ROOT / "tla/compiler_chir_bchir_eval/run_compiler_chir_bchir_eval.py"),
    ("tla:compiler_codegen_aarch64_win64", ROOT / "tla/compiler_codegen_aarch64_win64/run_compiler_codegen_aarch64_win64.py"),
    ("tla:rt_wasm_jspi_linear_mem", ROOT / "tla/rt_wasm_jspi_linear_mem/run_rt_wasm_jspi_linear_mem.py"),
    ("tla:stdlib_sync_atomic_conc", ROOT / "tla/stdlib_sync_atomic_conc/run_stdlib_sync_atomic_conc.py"),
    ("tla:stdx_actors_crypto_tls_x509", ROOT / "tla/stdx_actors_crypto_tls_x509/run_stdx_actors_crypto_tls_x509.py"),
    ("tla:tools_cjpm_workspace_lock", ROOT / "tla/tools_cjpm_workspace_lock/run_tools_cjpm_workspace_lock.py"),
    ("tla:spec_ch01_bnf_lexical_grammar", ROOT / "tla/spec_ch01_bnf_lexical_grammar/run_spec_ch01_bnf_lexical_grammar.py"),
    ("tla:spec_ch02_ch09_types_generics", ROOT / "tla/spec_ch02_ch09_types_generics/run_spec_ch02_ch09_types_generics.py"),
    ("tla:spec_ch03_ch04_scope_expr_pat", ROOT / "tla/spec_ch03_ch04_scope_expr_pat/run_spec_ch03_ch04_scope_expr_pat.py"),
    ("tla:spec_ch05_ch10_funcs_overloading", ROOT / "tla/spec_ch05_ch10_funcs_overloading/run_spec_ch05_ch10_funcs_overloading.py"),
    ("tla:spec_ch06_ch07_classes_props_init", ROOT / "tla/spec_ch06_ch07_classes_props_init/run_spec_ch06_ch07_classes_props_init.py"),
    ("tla:spec_ch08_ch11_extend_visibility", ROOT / "tla/spec_ch08_ch11_extend_visibility/run_spec_ch08_ch11_extend_visibility.py"),
    ("tla:spec_ch12_ch15_exc_concurrency", ROOT / "tla/spec_ch12_ch15_exc_concurrency/run_spec_ch12_ch15_exc_concurrency.py"),
    ("tla:spec_ch13_interop_c_ffi", ROOT / "tla/spec_ch13_interop_c_ffi/run_spec_ch13_interop_c_ffi.py"),
    ("tla:spec_ch14_metaprogramming", ROOT / "tla/spec_ch14_metaprogramming/run_spec_ch14_metaprogramming.py"),
    ("tla:spec_ch16_ch17_const_eval_anno", ROOT / "tla/spec_ch16_ch17_const_eval_anno/run_spec_ch16_ch17_const_eval_anno.py"),
    ("tla:spec_rt_schmon_width_iouring", ROOT / "tla/spec_rt_schmon_width_iouring/run_spec_rt_schmon_width_iouring.py"),
    ("tla:spec_stdx_http_timer_json_swar", ROOT / "tla/spec_stdx_http_timer_json_swar/run_spec_stdx_http_timer_json_swar.py"),
    ("tla:spec_rt_zgc_barriers_stackmap", ROOT / "tla/spec_rt_zgc_barriers_stackmap/run_spec_rt_zgc_barriers_stackmap.py"),
    ("tla:spec_cjcj_local_mode_modal", ROOT / "tla/spec_cjcj_local_mode_modal/run_spec_cjcj_local_mode_modal.py"),
    ("tla:spec_tools_lsp_cjpm_incremental", ROOT / "tla/spec_tools_lsp_cjpm_incremental/run_spec_tools_lsp_cjpm_incremental.py"),
    ("tla:spec_stdlib_net_io_fs_process", ROOT / "tla/spec_stdlib_net_io_fs_process/run_spec_stdlib_net_io_fs_process.py"),
    ("tla:spec_cjcj_chir_cjo_roundtrip", ROOT / "tla/spec_cjcj_chir_cjo_roundtrip/run_spec_cjcj_chir_cjo_roundtrip.py"),
    ("tla:spec_stdx_url_tar_zlib_ser", ROOT / "tla/spec_stdx_url_tar_zlib_ser/run_spec_stdx_url_tar_zlib_ser.py"),
    ("tla:spec_cjcj_llvm_gc_statepoint_abi", ROOT / "tla/spec_cjcj_llvm_gc_statepoint_abi/run_spec_cjcj_llvm_gc_statepoint_abi.py"),
    ("tla:spec_stdlib_math_convert_regex", ROOT / "tla/spec_stdlib_math_convert_regex/run_spec_stdlib_math_convert_regex.py"),
    ("tla:spec_stdlib_time_sort_sync_pool", ROOT / "tla/spec_stdlib_time_sort_sync_pool/run_spec_stdlib_time_sort_sync_pool.py"),
    ("tla:spec_cjcj_chir_opt_devirt_inline", ROOT / "tla/spec_cjcj_chir_opt_devirt_inline/run_spec_cjcj_chir_opt_devirt_inline.py"),
    ("tla:spec_cjcj_wasm_js_codegen", ROOT / "tla/spec_cjcj_wasm_js_codegen/run_spec_cjcj_wasm_js_codegen.py"),
    ("tla:spec_stdlib_collections_deep", ROOT / "tla/spec_stdlib_collections_deep/run_spec_stdlib_collections_deep.py"),
    ("tla:spec_stdx_http2_hpack_ws", ROOT / "tla/spec_stdx_http2_hpack_ws/run_spec_stdx_http2_hpack_ws.py"),
    ("tla:spec_tools_cjfmt_cjlint_cov_prof", ROOT / "tla/spec_tools_cjfmt_cjlint_cov_prof/run_spec_tools_cjfmt_cjlint_cov_prof.py"),
    ("tla:spec_cjcj_plugin_driver_options", ROOT / "tla/spec_cjcj_plugin_driver_options/run_spec_cjcj_plugin_driver_options.py"),
    ("tla:spec_stdx_actors_syntax_log", ROOT / "tla/spec_stdx_actors_syntax_log/run_spec_stdx_actors_syntax_log.py"),
    ("tla:spec_stdlib_swisstable_string", ROOT / "tla/spec_stdlib_swisstable_string/run_spec_stdlib_swisstable_string.py"),
    ("tla:spec_chir_llvm_wasm_refinement", ROOT / "tla/spec_chir_llvm_wasm_refinement/run_spec_chir_llvm_wasm_refinement.py"),
    ("tla:rt_remaining_100pct", ROOT / "tla/rt_remaining_100pct/run.py"),
    ("tla:spec_ch13_to_ch17_conformance", ROOT / "tla/spec_ch13_to_ch17_conformance/run.py"),
    ("tla:stdlib_io_regex_reflect_math", ROOT / "tla/stdlib_io_regex_reflect_math/run.py"),
    ("tla:stdx_protocols_codecs_actors", ROOT / "tla/stdx_protocols_codecs_actors/run.py"),
    ("tla:tools_cjpm_lint_fmt_cov_prof", ROOT / "tla/tools_cjpm_lint_fmt_cov_prof/run.py"),
    ("tla:spec_ch01_to_ch12_deep_gaps", ROOT / "tla/spec_ch01_to_ch12_deep_gaps/run.py"),
    ("tla:stdlib_remaining_100pct", ROOT / "tla/stdlib_remaining_100pct/run.py"),
    ("tla:stdlib_final_100pct", ROOT / "tla/stdlib_final_100pct/run.py"),
    ("tla:stdx_remaining_100pct", ROOT / "tla/stdx_remaining_100pct/run.py"),
    ("tla:stdx_final_100pct", ROOT / "tla/stdx_final_100pct/run.py"),
    ("tla:tools_final_100pct", ROOT / "tla/tools_final_100pct/run.py"),
    ("tla:rt_top50_l0_symbols", ROOT / "tla/rt_top50_l0_symbols/run.py"),
    ("tla:stdlib_stdx_tools_top_l0_symbols", ROOT / "tla/stdlib_stdx_tools_top_l0_symbols/run.py"),
    ("tla:rt_top_l0_memory_lifecycle", ROOT / "tla/rt_top_l0_memory_lifecycle/run.py"),
    ("tla:stdlib_stdx_tools_top_l0_contracts", ROOT / "tla/stdlib_stdx_tools_top_l0_contracts/run.py"),
    ("tla:rt_top_l0_types_demangling", ROOT / "tla/rt_top_l0_types_demangling/run.py"),
    ("tla:stdlib_top_l0_contracts", ROOT / "tla/stdlib_top_l0_contracts/run.py"),
    ("tla:stdx_tools_top_l0_contracts", ROOT / "tla/stdx_tools_top_l0_contracts/run.py"),
    ("tla:rt_top_l0_loader_scheduler_io", ROOT / "tla/rt_top_l0_loader_scheduler_io/run.py"),
    ("tla:concurrency_bmc", ROOT / "tla/concurrency_bmc/run.py"),
    ("tla:deep_zgc_sched_bmc", ROOT / "tla/deep_zgc_sched_bmc/run.py"),
]

# One step per core harness. Together they take longer than any other CBMC suite.
CORE_HARNESSES = {f"cbmc:core_{harness.name}": harness.name for harness in HARNESSES}

CBMC_SCRIPTS = [
    *((name, ROOT / "cbmc/run_cbmc.py") for name in CORE_HARNESSES),
    ("cbmc:ext", ROOT / "cbmc/ext/run_cbmc_ext.py"),
    ("cbmc:ext_ffi", ROOT / "cbmc/ext_ffi/run_cbmc_ext_ffi.py"),
    ("cbmc:binary_parsers", ROOT / "cbmc/binary_parsers/run_cbmc_binary_parsers.py"),
    ("cbmc:stdlib_io_fs", ROOT / "cbmc/stdlib_io_fs/run_cbmc_stdlib_io_fs.py"),
    ("cbmc:stdx_crypto", ROOT / "cbmc/stdx_crypto/run_cbmc_stdx_crypto.py"),
    ("cbmc:stdlib_native_c", ROOT / "cbmc/stdlib_native_c/run_cbmc_stdlib_native_c.py"),
    ("cbmc:stdx_fuzz_net_c", ROOT / "cbmc/stdx_fuzz_net_c/run_cbmc_stdx_fuzz_net_c.py"),
    ("cbmc:stdx_tls_impl_c", ROOT / "cbmc/stdx_tls_impl_c/run_cbmc_stdx_tls_impl_c.py"),
    ("cbmc:stdx_tls_ciphers_bio_c", ROOT / "cbmc/stdx_tls_ciphers_bio_c/run_cbmc_stdx_tls_ciphers_bio_c.py"),
    ("cbmc:stdlib_posix_net_proc_c", ROOT / "cbmc/stdlib_posix_net_proc_c/run_cbmc_stdlib_posix_net_proc_c.py"),
    ("cbmc:stdx_crypto_compress_c", ROOT / "cbmc/stdx_crypto_compress_c/run_cbmc_stdx_crypto_compress_c.py"),
    ("cbmc:stdlib_remaining_c", ROOT / "cbmc/stdlib_remaining_c/run_cbmc_stdlib_remaining_c.py"),
    ("cbmc:std_ast_macro_host_c", ROOT / "cbmc/std_ast_macro_host_c/run_cbmc_std_ast_macro_host_c.py"),
    ("cbmc:cjcj_runtime_c_abi", ROOT / "cbmc/cjcj_runtime_c_abi/run_cbmc_cjcj_runtime_c_abi.py"),
]

SMT_SCRIPTS = [
    ("llvm_smt:core", ROOT / "llvm_smt/run_alive2.py"),
    ("llvm_smt:ext", ROOT / "llvm_smt/ext/run_smt_ext.py"),
    ("llvm_smt:sema_chir", ROOT / "llvm_smt/compiler_sema_chir/run_compiler_sema_chir.py"),
    ("llvm_smt:codegen_wasm", ROOT / "llvm_smt/compiler_codegen_wasm/run_compiler_codegen_wasm.py"),
    ("llvm_smt:stdlib_core_math", ROOT / "llvm_smt/stdlib_core_math/run_stdlib_core_math.py"),
    ("llvm_smt:compiler_chir_opt", ROOT / "llvm_smt/compiler_chir_opt/run_compiler_chir_opt.py"),
    ("llvm_smt:compiler_sema_deep", ROOT / "llvm_smt/compiler_sema_deep/run_compiler_sema_deep.py"),
    ("llvm_smt:compiler_codegen_deep", ROOT / "llvm_smt/compiler_codegen_deep/run_compiler_codegen_deep.py"),
    ("llvm_smt:llvm_passes", ROOT / "llvm_smt/llvm_passes/run_llvm_passes_smt.py"),
    ("llvm_smt:compiler_chir_closure_devirt", ROOT / "llvm_smt/compiler_chir_closure_devirt/run_compiler_chir_closure_devirt.py"),
    ("llvm_smt:compiler_sema_generics_types", ROOT / "llvm_smt/compiler_sema_generics_types/run_compiler_sema_generics_types.py"),
    ("llvm_smt:compiler_cjo_macro_meta", ROOT / "llvm_smt/compiler_cjo_macro_meta/run_compiler_cjo_macro_meta.py"),
    ("llvm_smt:compiler_codegen_gc_eh", ROOT / "llvm_smt/compiler_codegen_gc_eh/run_compiler_codegen_gc_eh.py"),
    ("llvm_smt:compiler_frontend_lex_parse", ROOT / "llvm_smt/compiler_frontend_lex_parse/run_compiler_frontend_lex_parse.py"),
    ("llvm_smt:llvm_cj_backend_passes", ROOT / "llvm_smt/llvm_cj_backend_passes/run_llvm_cj_backend_passes.py"),
    ("llvm_smt:compiler_sema_modal_niche", ROOT / "llvm_smt/compiler_sema_modal_niche/run_compiler_sema_modal_niche.py"),
    ("llvm_smt:compiler_codegen_aarch64_win64", ROOT / "llvm_smt/compiler_codegen_aarch64_win64/run_compiler_codegen_aarch64_win64.py"),
    ("llvm_smt:compiler_chir_bce_inline", ROOT / "llvm_smt/compiler_chir_bce_inline/run_compiler_chir_bce_inline.py"),
    ("llvm_smt:compiler_sema_generics_variance", ROOT / "llvm_smt/compiler_sema_generics_variance/run_compiler_sema_generics_variance.py"),
    ("llvm_smt:compiler_wasm_eh_jspi", ROOT / "llvm_smt/compiler_wasm_eh_jspi/run_compiler_wasm_eh_jspi.py"),
    ("llvm_smt:compiler_cjo_flatbuffers_abi", ROOT / "llvm_smt/compiler_cjo_flatbuffers_abi/run_compiler_cjo_flatbuffers_abi.py"),
    ("llvm_smt:compiler_sema_overload_inference", ROOT / "llvm_smt/compiler_sema_overload_inference/run_compiler_sema_overload_inference.py"),
    ("llvm_smt:compiler_chir_closure_eh_cfg", ROOT / "llvm_smt/compiler_chir_closure_eh_cfg/run_compiler_chir_closure_eh_cfg.py"),
    ("llvm_smt:rt_asm_mc_binary_lowering", ROOT / "llvm_smt/rt_asm_mc_binary_lowering/run_rt_asm_mc_binary_lowering.py"),
    ("llvm_smt:chir_lowering_closure_vtable", ROOT / "llvm_smt/chir_lowering_closure_vtable/run.py"),
    ("llvm_smt:codegen_abi_rtti_dwarf", ROOT / "llvm_smt/codegen_abi_rtti_dwarf/run.py"),
    ("llvm_smt:frontend_parse_macro_driver", ROOT / "llvm_smt/frontend_parse_macro_driver/run.py"),
    ("llvm_smt:llvm_passes_cj_pipeline", ROOT / "llvm_smt/llvm_passes_cj_pipeline/run.py"),
    ("llvm_smt:sema_flow_patterns_generics", ROOT / "llvm_smt/sema_flow_patterns_generics/run.py"),
    ("llvm_smt:chir_remaining_100pct", ROOT / "llvm_smt/chir_remaining_100pct/run.py"),
    ("llvm_smt:cjcj_final_100pct", ROOT / "llvm_smt/cjcj_final_100pct/run.py"),
    ("llvm_smt:codegen_driver_remaining_100pct", ROOT / "llvm_smt/codegen_driver_remaining_100pct/run.py"),
    ("llvm_smt:llvm_cangjie_upstream_passes", ROOT / "llvm_smt/llvm_cangjie_upstream_passes/run.py"),
    ("llvm_smt:sema_remaining_100pct", ROOT / "llvm_smt/sema_remaining_100pct/run.py"),
    ("llvm_smt:chir_top_l0_symbols", ROOT / "llvm_smt/chir_top_l0_symbols/run.py"),
    ("llvm_smt:sema_wasm_top_l0_symbols", ROOT / "llvm_smt/sema_wasm_top_l0_symbols/run.py"),
    ("llvm_smt:cjcj_codegen_driver_top_l0", ROOT / "llvm_smt/cjcj_codegen_driver_top_l0/run.py"),
    ("llvm_smt:cjcj_parse_macro_meta_top_l0", ROOT / "llvm_smt/cjcj_parse_macro_meta_top_l0/run.py"),
    ("llvm_smt:chir_sema_top_l0_guards", ROOT / "llvm_smt/chir_sema_top_l0_guards/run.py"),
    ("llvm_smt:codegen_wasm_top_l0_contracts", ROOT / "llvm_smt/codegen_wasm_top_l0_contracts/run.py"),
    ("llvm_smt:cjcj_top_l0_contracts", ROOT / "llvm_smt/cjcj_top_l0_contracts/run.py"),
    ("llvm_smt:llvm_passes_32bit_align_invariant", ROOT / "llvm_smt/llvm_passes_32bit_align_invariant/run.py"),
    ("llvm_smt:wasm_host_import_abi_contract", ROOT / "llvm_smt/wasm_host_import_abi_contract/run.py"),
    ("llvm_smt:browser_reentrancy_and_index_refinement", ROOT / "llvm_smt/browser_reentrancy_and_index_refinement/run.py"),
    ("llvm_smt:chir_llvm_tv", ROOT / "llvm_smt/chir_llvm_tv/run.py"),
    ("llvm_smt:deep_cjcj_chir_opt", ROOT / "llvm_smt/deep_cjcj_chir_opt/run.py"),
    ("llvm_smt:deep_cjcj_frontend", ROOT / "llvm_smt/deep_cjcj_frontend/run.py"),
    ("llvm_smt:sema_extension_contracts", ROOT / "llvm_smt/sema_extension_contracts/run.py"),
    ("llvm_smt:deep_http_json_io", ROOT / "llvm_smt/deep_http_json_io/run.py"),
    ("llvm_smt:deep_stdlib_core_ast_regex", ROOT / "llvm_smt/deep_stdlib_core_ast_regex/run.py"),
    ("llvm_smt:deep_tools_llvm", ROOT / "llvm_smt/deep_tools_llvm/run.py"),
    ("llvm_smt:deep_wasm_plugin_ffi", ROOT / "llvm_smt/deep_wasm_plugin_ffi/run.py"),
    ("llvm_smt:spec_conformance", ROOT / "llvm_smt/spec_conformance/run.py"),
    ("llvm_smt:stdlib_algo_numeric", ROOT / "llvm_smt/stdlib_algo_numeric/run.py"),
    ("llvm_smt:tools_deep", ROOT / "llvm_smt/tools_deep/run.py"),
    ("llvm_smt:deep_stdlib_stdx", ROOT / "llvm_smt/deep_stdlib_stdx/run.py"),
    ("llvm_smt:deep_cjcj_llvm_backend", ROOT / "llvm_smt/deep_cjcj_llvm_backend/run.py"),
    ("llvm_smt:chir_alive2_tv", ROOT / "llvm_smt/chir_alive2_tv/run.py"),
    ("llvm_smt:deep_driver_build", ROOT / "llvm_smt/deep_driver_build/run.py"),
    ("llvm_smt:deep_wasm_browser_e2e", ROOT / "llvm_smt/deep_wasm_browser_e2e/run.py"),
    ("llvm_smt:deep_gc_safepoint_abi", ROOT / "llvm_smt/deep_gc_safepoint_abi/run.py"),
    ("llvm_smt:deep_stdlib_stdx_safety", ROOT / "llvm_smt/deep_stdlib_stdx_safety/run.py"),
    ("llvm_smt:deep_stdx_json_syntax", ROOT / "llvm_smt/deep_stdx_json_syntax/run.py"),
    ("llvm_smt:deep_cjcj_sema_macro", ROOT / "llvm_smt/deep_cjcj_sema_macro/run.py"),
    ("llvm_smt:deep_stdlib_l0", ROOT / "llvm_smt/deep_stdlib_l0/run.py"),
    ("llvm_smt:deep_tools", ROOT / "llvm_smt/deep_tools/run.py"),
    ("llvm_smt:deep_cjcj_sema_generics", ROOT / "llvm_smt/deep_cjcj_sema_generics/run.py"),
    ("llvm_smt:deep_cjcj_diag_macro_basic", ROOT / "llvm_smt/deep_cjcj_diag_macro_basic/run.py"),
    ("llvm_smt:deep_cjcj_chir_algebra", ROOT / "llvm_smt/deep_cjcj_chir_algebra/run.py"),
    ("llvm_smt:deep_cjcj_wasm_lltext", ROOT / "llvm_smt/deep_cjcj_wasm_lltext/run.py"),
    ("llvm_smt:deep_stdlib_math_time_unicode", ROOT / "llvm_smt/deep_stdlib_math_time_unicode/run.py"),
    ("llvm_smt:deep_cjcj_ast_parse_inc", ROOT / "llvm_smt/deep_cjcj_ast_parse_inc/run.py"),
    ("llvm_smt:deep_cjcj_modules_cjo", ROOT / "llvm_smt/deep_cjcj_modules_cjo/run.py"),
    ("llvm_smt:deep_cjcj_bchir_ast2chir", ROOT / "llvm_smt/deep_cjcj_bchir_ast2chir/run.py"),
    ("llvm_smt:deep_stdlib_core_io_regex", ROOT / "llvm_smt/deep_stdlib_core_io_regex/run.py"),
    ("llvm_smt:deep_tools_l0_sweep", ROOT / "llvm_smt/deep_tools_l0_sweep/run.py"),
    ("llvm_smt:deep_cjcj_chir_mono_types", ROOT / "llvm_smt/deep_cjcj_chir_mono_types/run.py"),
    ("llvm_smt:deep_runtime_l0_bmc", ROOT / "llvm_smt/deep_runtime_l0_bmc/run.py"),
    ("llvm_smt:deep_cjcj_codegen_llvm", ROOT / "llvm_smt/deep_cjcj_codegen_llvm/run.py"),
    ("llvm_smt:deep_cjcj_plugin_inc", ROOT / "llvm_smt/deep_cjcj_plugin_inc/run.py"),
    ("llvm_smt:deep_cjcj_sema_expr_flow", ROOT / "llvm_smt/deep_cjcj_sema_expr_flow/run.py"),
    ("llvm_smt:deep_stdlib_fs_sync_random", ROOT / "llvm_smt/deep_stdlib_fs_sync_random/run.py"),
    ("llvm_smt:declaration_calls", ROOT / "llvm_smt/declaration_calls/run.py"),
    ("llvm_smt:stdx_body_contracts", ROOT / "llvm_smt/stdx_body_contracts/run.py"),
    ("llvm_smt:v011_contracts", ROOT / "llvm_smt/v011_contracts/run.py"),
    ("llvm_smt:fail_closed_contracts", ROOT / "llvm_smt/fail_closed_contracts/run.py"),
    ("llvm_smt:ast_decoder_contracts", ROOT / "llvm_smt/ast_decoder_contracts/run.py"),
    ("llvm_smt:chir_opt_contracts", ROOT / "llvm_smt/chir_opt_contracts/run.py"),
    ("llvm_smt:arraycopy_contracts", ROOT / "llvm_smt/arraycopy_contracts/run.py"),
    ("llvm_smt:ast_cache_contracts", ROOT / "llvm_smt/ast_cache_contracts/run.py"),
    ("llvm_smt:temp_session_contracts", ROOT / "llvm_smt/temp_session_contracts/run.py"),
]

VCGEN_SCRIPTS = [
    ("vcgen:vcgen_cjcj_backend", ROOT / "vcgen/vcgen_cjcj_backend/run.py"),
    ("vcgen:vcgen_cjcj_ext", ROOT / "vcgen/vcgen_cjcj_ext/run.py"),
    ("vcgen:vcgen_cjcj_frontend", ROOT / "vcgen/vcgen_cjcj_frontend/run.py"),
    ("vcgen:vcgen_runtime", ROOT / "vcgen/vcgen_runtime/run.py"),
    ("vcgen:vcgen_runtime_ext", ROOT / "vcgen/vcgen_runtime_ext/run.py"),
    ("vcgen:vcgen_stdlib", ROOT / "vcgen/vcgen_stdlib/run.py"),
    ("vcgen:vcgen_stdlib_ext", ROOT / "vcgen/vcgen_stdlib_ext/run.py"),
    ("vcgen:vcgen_stdx", ROOT / "vcgen/vcgen_stdx/run.py"),
    ("vcgen:vcgen_stdx_cj", ROOT / "vcgen/vcgen_stdx_cj/run.py"),
    ("vcgen:vcgen_stdx_ext", ROOT / "vcgen/vcgen_stdx_ext/run.py"),
    ("vcgen:vcgen_tools", ROOT / "vcgen/vcgen_tools/run.py"),
    ("vcgen:vcgen_tools_ext", ROOT / "vcgen/vcgen_tools_ext/run.py"),
    ("vcgen:vcgen_stdx_crypto_tls", ROOT / "vcgen/vcgen_stdx_crypto_tls/run.py"),
]

def resolve_repos(args) -> dict[str, Path]:
    repos: dict[str, Path] = {}
    search_parents = [ROOT.parent]
    if args.rt and args.rt.is_dir():
        search_parents.insert(0, args.rt.resolve().parent)

    if not args.no_siblings:
        for parent in search_parents:
            for key, (names, probe) in SIBLING_PROBES.items():
                if key in repos:
                    continue
                for name in names:
                    cand = parent / name
                    if (cand / probe).exists():
                        repos[key] = cand.resolve()
                        break

    for key in ("rt", "cjcj", "stdlib", "stdx", "tools", "llvm"):
        val = getattr(args, key)
        if val is not None:
            repos[key] = val.resolve()
        elif root := os.environ.get(key.upper() + "_ROOT"):
            repos[key] = Path(root).resolve()
    return repos


def script_supported_flags(script: Path) -> set[str]:
    """Inspect `--help` output so optional flags are forwarded safely."""
    try:
        src = script.read_text(encoding="utf-8", errors="replace")
        if not any(tok in src for tok in ("argparse", "--help", "smt.arguments(", "smt.options(", "smt.sources(", "options(")):
            return set()
        p = subprocess.run(
            [sys.executable, str(script), "--help"],
            text=True,
            capture_output=True,
            timeout=15,
        )
        return set(re.findall(r"--[a-z0-9-]+", p.stdout + p.stderr))
    except Exception:
        return set()


def run_step(name: str, cmd: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> tuple[str, float]:
    print(f"\n>>> [{name}] {' '.join(cmd)}", flush=True)
    t0 = time.time()
    p = subprocess.run(cmd, cwd=str(cwd) if cwd else None, env=env)
    dt = time.time() - t0
    status = "PASS" if p.returncode == 0 else "FAIL"
    print(f"<<< [{name}] {status} (exit={p.returncode}, {dt:.2f}s)", flush=True)
    return status, dt


def run_tlc_on_new_specs(require_tlc: bool) -> tuple[str, float]:
    start = time.time()
    root = ROOT / "tla"
    # Extra configurations include deliberate violations run by individual suites.
    models = sorted(p for p in root.rglob("*.tla") if p.parent != root / "existing"
                    and not re.fullmatch(r".+_TTrace_\d+\.tla", p.name))
    if not models:
        print("[FAIL] No TLC models discovered")
        return "FAIL", time.time() - start
    outcomes = {check_tlc(model, require_tlc) for model in models}
    if Status.FAIL in outcomes:
        return "FAIL", time.time() - start
    return ("SKIP" if Status.SKIP in outcomes else "PASS"), time.time() - start


ABI_STEPS = ("abi_6repos", "source_anchors", "coverage_gate")
SHARDED_SUITES = ("cbmc", "tla-bfs", "llvm", "vcgen")


def registered_specs(suite):
    """Names of the steps that an unsharded run of `suite` reports."""
    scripts = {"cbmc": CBMC_SCRIPTS, "tla-bfs": BFS_SCRIPTS, "llvm": SMT_SCRIPTS, "vcgen": VCGEN_SCRIPTS}
    if suite in scripts:
        return [name for name, _ in scripts[suite]]
    return {"tla-tlc": ["tla:tlc-specs"], "abi": list(ABI_STEPS)}[suite]


def main() -> int:
    parser = argparse.ArgumentParser(description="Unified runner for all cjcj-formal suites.")
    parser.add_argument("--rt", type=Path, help="cjcj-runtime checkout")
    parser.add_argument("--cjcj", type=Path, help="cjcj compiler checkout")
    parser.add_argument("--stdlib", type=Path, help="cjcj-std checkout (contains libs/std)")
    parser.add_argument("--stdx", type=Path, help="cjcj-stdx checkout")
    parser.add_argument("--tools", type=Path, help="cjcj-tools checkout")
    parser.add_argument("--llvm", type=Path, help="cjcj-llvm checkout")
    parser.add_argument("--no-siblings", action="store_true", help="disable sibling auto-discovery")
    parser.add_argument("--require-tlc", action="store_true", help="fail if TLC is unavailable")
    parser.add_argument("--require-cbmc", action="store_true", help="fail if CBMC is unavailable")
    parser.add_argument("--require-alive2", action="store_true", help="fail if alive-tv is unavailable")
    parser.add_argument("--require-all-repos", action="store_true", help="fail if any of the 6 repos is absent")
    parser.add_argument("--min-rt-pkg-pct", type=float, default=0.0, help="minimum runtime core package coverage percent")
    parser.add_argument("--min-compiler-pkg-pct", type=float, default=0.0, help="minimum compiler core package coverage percent")
    parser.add_argument("--coverage-md", type=Path, help="optional path to write Markdown coverage report")
    parser.add_argument(
        "--suite",
        choices=("all", "tla", "tla-bfs", "tla-tlc", "cbmc", "llvm", "vcgen", "abi"),
        default="all",
        help="run only a specific suite (default: all)",
    )
    parser.add_argument("--jobs", type=int, default=1, help="parallel verification steps (default: 1)")
    parser.add_argument("--shard-index", type=int, default=0, help="0-based shard index of --suite")
    parser.add_argument("--shard-count", type=int, default=1, help=f"total shards of --suite ({', '.join(SHARDED_SUITES)})")
    parser.add_argument("--list", action="store_true", help="print the specs of the selected shard and exit")
    parser.add_argument("--manifest", type=Path, help="write the executed specs and their results as JSON")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if not 0 <= args.shard_index < args.shard_count:
        parser.error("expected 0 <= shard-index < shard-count")
    if args.shard_count > 1 and args.suite not in SHARDED_SUITES:
        parser.error(f"--suite {args.suite} cannot be sharded")
    if (args.list or args.manifest) and args.suite in ("all", "tla"):
        parser.error("--list and --manifest need a single suite")
    if args.list:
        print("\n".join(partition(registered_specs(args.suite), args.shard_count)[args.shard_index]))
        return 0

    for key in ("rt", "cjcj", "stdlib", "stdx", "tools", "llvm"):
        val = getattr(args, key)
        if val is not None and not val.is_dir():
            parser.error(f"--{key}: {val} is not a directory")

    repos = resolve_repos(args)
    with witness_root(repos.get("stdlib")) as stdlib:
        return verify(args, repos, stdlib)


def verify(args, repos, stdlib):
    repo_args: list[str] = []
    step_env = dict(os.environ)
    step_env["FORMAL_ROOT"] = str(ROOT)
    step_env["PYTHONDONTWRITEBYTECODE"] = "1"
    if step_env.get("TLC_JAR"):
        step_env.setdefault("TLA2TOOLS_JAR", step_env["TLC_JAR"])
    ENV_MAP = {
        "rt": ("RUNTIME_ROOT", "RT_ROOT", "CJCJ_RUNTIME"),
        "cjcj": ("CJCJ_ROOT", "CJCJ"),
        "stdlib": ("STDLIB_ROOT",),
        "stdx": ("STDX_ROOT",),
        "tools": ("TOOLS_ROOT", "CJCJ_TOOLS_ROOT"),
        "llvm": ("LLVM_ROOT", "CJ_LLVM_SRC"),
    }
    for key in ("rt", "cjcj", "stdlib", "stdx", "tools", "llvm"):
        if key in repos:
            repo_args.extend([f"--{key}", str(repos[key])])
    # Only frozen suites need the old paths. ABI and coverage take real roots.
    if stdlib is not None:
        repos["stdlib"] = stdlib
    for key in repos:
        for env_name in ENV_MAP[key]:
            step_env[env_name] = str(repos[key])

    def forward_repo_flags(flags: set[str]) -> list[str]:
        out: list[str] = []
        for key in ("rt", "cjcj", "stdlib", "stdx", "tools", "llvm"):
            if key in repos:
                if f"--{key}" in flags:
                    out.extend([f"--{key}", str(repos[key])])
                elif key == "rt" and "--runtime" in flags:
                    out.extend(["--runtime", str(repos[key])])
                elif key == "tools" and "--repo" in flags:
                    out.extend(["--repo", str(repos[key])])
        return out

    start = time.time()
    summary: list[tuple[str, str, float]] = []

    def run_script(item):
        name, script = item
        if not script.is_file():
            print(f"\n>>> [{name}] FAIL ({script.relative_to(ROOT)} not present)", flush=True)
            return "FAIL", 0.0
        cmd = [sys.executable, str(script)]
        if name in CORE_HARNESSES:
            cmd.extend(["--only", CORE_HARNESSES[name]])
        # VCGen and paired-proof runners read roots from step_env. Some execute
        # unconditionally on import, so never invoke them to probe --help.
        if not (name.startswith("vcgen:") or name.split(":")[-1] in PAIRED_SUITES):
            flags = script_supported_flags(script)
            if args.verbose and ("-v" in flags or "--verbose" in flags):
                cmd.append("-v" if "-v" in flags else "--verbose")
            for required, flag in (
                (args.require_tlc, "--require-tlc"),
                (args.require_cbmc, "--require-cbmc"),
                (args.require_alive2, "--require-alive2"),
                (args.require_all_repos, "--require-sources"),
            ):
                if required and flag in flags:
                    cmd.append(flag)
            if args.jobs > 1 and name.startswith("cbmc:") and "--jobs" in flags:
                cmd.extend(["--jobs", str(max(1, (os.cpu_count() or 1) // args.jobs))])
            cmd.extend(forward_repo_flags(flags))
        return run_step(name, cmd, env=step_env)

    def shard(scripts):
        owned = set(partition([name for name, _ in scripts], args.shard_count)[args.shard_index])
        return [item for item in scripts if item[0] in owned]

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        pending = []
        if args.suite in ("all", "tla", "tla-tlc"):
            pending.append(("tla:tlc-specs", pool.submit(run_tlc_on_new_specs, args.require_tlc)))
        for family, scripts in (
            ("cbmc", CBMC_SCRIPTS),
            ("tla-bfs", BFS_SCRIPTS),
            ("llvm", SMT_SCRIPTS),
        ):
            if args.suite not in ("all", family) and not (args.suite == "tla" and family == "tla-bfs"):
                continue
            for item in shard(scripts):
                pending.append((item[0], pool.submit(run_script, item)))
                # Finish the FFI length sweep (30s per query) before starting
                # the CBMC drivers that each allocate a pool of their own.
                if item[0] == "cbmc:ext_ffi" and args.jobs > 1:
                    pending[-1][1].result()
        for name, result in pending:
            summary.append((name, *result.result()))

    # VCGen starts its own process pools. Run these serially after the
    # time-budgeted CBMC and TLC checks, even with --jobs.
    if args.suite in ("all", "vcgen"):
        for item in shard(VCGEN_SCRIPTS):
            summary.append((item[0], *run_script(item)))

    # ---- Suite 4: Cross-Repo ABI Matrix, Source Anchors & Coverage Gate ----
    if args.suite in ("all", "abi"):
        abi_cmd = [sys.executable, str(ROOT / "abi_matrix/check_abi_6repos.py")] + repo_args
        if args.no_siblings:
            abi_cmd.append("--no-siblings")
        if args.require_all_repos:
            abi_cmd.append("--require-all")
        st, dt = run_step("abi_6repos", abi_cmd)
        summary.append(("abi_6repos", st, dt))

        anc_cmd = [sys.executable, str(ROOT / "scripts/check_source_anchors.py")] + repo_args
        if args.no_siblings:
            anc_cmd.append("--no-siblings")
        if args.require_all_repos:
            anc_cmd.append("--require-all")
        if args.verbose:
            anc_cmd.append("-v")
        st, dt = run_step("source_anchors", anc_cmd)
        summary.append(("source_anchors", st, dt))

        cov_script = ROOT / "scripts/coverage_report.py"
        if cov_script.is_file():
            cov_cmd = [sys.executable, str(cov_script)] + repo_args
            if args.min_rt_pkg_pct > 0:
                cov_cmd.extend(["--min-rt-pkg-pct", str(args.min_rt_pkg_pct)])
            if args.min_compiler_pkg_pct > 0:
                cov_cmd.extend(["--min-compiler-pkg-pct", str(args.min_compiler_pkg_pct)])
            if args.coverage_md:
                cov_cmd.extend(["--markdown", str(args.coverage_md)])
            st, dt = run_step("coverage_gate", cov_cmd)
            summary.append(("coverage_gate", st, dt))

    # ---- Summary ----
    total_dt = time.time() - start
    print("\n================ cjcj-formal verification summary ================")
    for name, st, dt in summary:
        print(f"  {st:<4}  {name:<38}  ({dt:.2f}s)")
    n_pass = sum(1 for _, s, _ in summary if s == "PASS")
    n_fail = sum(1 for _, s, _ in summary if s == "FAIL")
    n_skip = sum(1 for _, s, _ in summary if s == "SKIP")
    print(f"Total: {n_pass} passed, {n_fail} failed, {n_skip} skipped in {total_dt:.2f}s")
    print("==================================================================")
    if args.manifest:
        args.manifest.parent.mkdir(parents=True, exist_ok=True)
        args.manifest.write_text(json.dumps({
            "suite": args.suite,
            "shard_index": args.shard_index,
            "shard_count": args.shard_count,
            "results": [{"name": n, "status": st, "seconds": round(dt, 2)} for n, st, dt in summary],
        }, indent=2) + "\n")
    return 1 if n_fail else 0


if __name__ == "__main__":
    sys.exit(main())
