"""Decision and evaluation-safety contracts on real semantic guards.

A certificate is a minimal set of facts sufficient to take a branch. E.g.
AB Ac means A together with either B or the absence of C. Each letter
denotes a *positive* observation, ordered by the source operands, independent
of the extracted connectives. Lowercase denotes false. Equality is positive
even for !=. For >= (<=) the observation is strict < (>). let None observes
absence. Predicate results are free, so we check even states the caller
may rule out. The entire declaration is pinned in bodies.json.

Each contract also proves the precise short-circuit read set, independently
derived from suffix sensitivity of its certificate truth table. In particular,
dereferences in a skipped suffix must not execute even if eagerly reading
them would give the same final Bool. Read-once formulas over independent
observations have this ordered minimal evaluation property.
"""

import re
from functools import lru_cache
from itertools import product
from string import ascii_uppercase
import z3 as z
from engine import clause, register, tree, compare, source


@lru_cache(None)
def decision_table(words):
    terms = words.split()
    count = len(set(words.replace(" ", "").upper()))
    assert set(words.replace(" ", "").upper()) == set(ascii_uppercase[:count])

    def accepts(values):
        return any(all(values[ord(c.upper()) - 65] == c.isupper() for c in t) for t in terms)

    table = {v: accepts(v) for v in product((False, True), repeat=count)}

    # Independent reduced ordered decision diagram. Eliminate a read exactly
    # when both restrictions give the same function of the unread suffix.
    def branch(prefix):
        i = len(prefix)
        if i == count:
            return int(table[prefix])
        zero, one = [branch(prefix + (b,)) for b in (False, True)]
        return zero if zero == one else (i, zero, one)

    return count, branch(())


def oracle(node, facts, width):
    # bit zero = decision, bits 1..n = observations actually needed
    if isinstance(node, int):
        return z.BitVecVal(node, width)
    i, left, right = node
    return (1 << (i + 1)) | z.If(facts[i], oracle(right, facts, width), oracle(left, facts, width))


def decision(src, n, words):
    count, diagram = decision_table(words)
    width = count + 1
    facts, reads, domain = [], [], []
    literals = {}
    numeric_limits = dict(
        re.findall(r"const (MAX_TYPE_ALIAS_\w+): Int64 = (\d+)", "\n".join(source("TypeManager")[0][:20]))
    )

    def operand(text):
        if text in numeric_limits:
            text = numeric_limits[text]
        if re.fullmatch(r"[0-9]+(?:u64)?", text):
            return z.BitVecVal(int(text.removesuffix("u64")), 64)
        if text.startswith('"') or re.fullmatch(r"\w+\.[A-Z_0-9]+", text):
            return z.BitVecVal(literals.setdefault(text, len(literals) + 1), 64)
        if " + " in text:
            left, right = text.split(" + ", 1)
            val = operand(left) + operand(right)
            domain.append(val >= 0)
            return val
        if text.endswith(" - 1"):
            return operand(text[:-4]) - 1
        val = z.BitVec(text, 64)
        if text.endswith((".size", ".arity", "Count()")) or text in (
            "idx",
            "i",
            "flowTryDepth",
            "budget.steps",
            "n",
        ):
            domain.append(val >= 0)
        return val

    def visit(t, active):
        op = t[0]
        if op == "!":
            return z.Not(visit(t[1], active))
        if op in ("&&", "||"):
            first = visit(t[1], active)
            second = visit(t[2], z.And(active, first if op == "&&" else z.Not(first)))
            return z.And(first, second) if op == "&&" else z.Or(first, second)
        i = len(facts)
        if op == "atom":
            label = t[1]
            if label.endswith(".isNone()"):
                value = fact = z.Not(z.Bool(label[:-9] + ".isSome()"))
            else:
                value = fact = z.Bool(label)
        else:
            # Repeated operands share a value. Tag equality uses distinct
            # tokens. Sizes and ordinary indices are nonnegative Int64.
            a, b = operand(t[1]), operand(t[2])
            unsigned = t[2].endswith("u64")
            value = z.UGT(a, b) if unsigned and op == ">" else compare(op, a, b)
            if op in ("==", "!="):
                fact = (a ^ b) == 0
            elif op in ("<", ">="):
                fact = z.And(a <= b, a != b)
            else:
                fact = z.And(z.ULE(b, a) if unsigned else b <= a, b != a)
        facts.append(fact)
        reads.append(z.If(active, z.BitVecVal(2 << (i), width), z.BitVecVal(0, width)))
        return value

    result = visit(tree(src.read(n)), z.BoolVal(True))
    if len(facts) != count:
        raise ValueError((tree(src.read(n)), words))
    trace = z.If(result, z.BitVecVal(1, width), z.BitVecVal(0, width))
    for read in reads:
        trace = trace | read
    expected = oracle(diagram, facts, width)
    # Demand a changed outcome in addition to a trace mismatch for the
    # control. Eager evaluation alone cannot count as a killed mutant.
    bad = trace != expected
    if src.change:
        bad = z.And(bad, z.Extract(0, 0, trace) != z.Extract(0, 0, expected))
    return z.And(bad, *domain)


def contracts(file, rows):
    for row in rows.strip().splitlines():
        line, name, words = row.split(maxsplit=2)
        n = int(line)
        text = clause(file, n)
        operator = tree(text)[0]
        if operator not in ("&&", "||"):
            raise ValueError((file, n, text))
        # Prefer changing the first short-circuit connective. This can
        # change evaluation even on states where the branch result agrees.
        change = (n, operator, "||" if operator == "&&" else "&&")
        register(
            name,
            file,
            n,
            name.replace("_", " ") + " decision and exact short-circuit reads",
            change,
            lambda src, n=n, words=words: decision(src, n, words),
        )


contracts(
    "TypeRelations",
    """
9 arkts_root_package_and_name AB
16 arkts_leaf_origin A BC
106 nominal_identity_mismatch a b
151 any_cross_kind_identity AB
""",
)
contracts(
    "JoinAndMeet",
    """
47 mixed_function_join AB
73 mixed_tuple_join AB
204 joined_signature_well_formed AB
250 join_erases_ignored_or_bottom A B
354 invalid_or_nondominating_join A b
411 visible_function_components AB
""",
)
contracts(
    "TypeManager",
    """
420 constructed_function_placeholder ABC
447 function_descriptor_mismatch a b c d e f g
587 proxy_generation_and_snapshot ABC
669 slot_shape_mismatch a b c d e f
738 live_local_type_identity ABC
754 canonical_intern_reuse ABC
1203 primitive_kind_window ab
1243 core_future_unary_identity ABC
1255 local_type_cache_hit ABC
1293 malformed_parameter_mode_vector ab
1396 singleton_instantiation_shortcut AB
1441 generic_or_set_instantiation A B C
1462 skip_unneeded_instantiation A b c
1619 universal_variable_no_recovery A b
1761 multidimensional_array_peel aB
1803 unextended_class_interface_receiver ABc
1911 declared_nominal_supertype AB
1987 imported_visible_declaration aB
2133 implicit_extension_lookup AbC
2196 equality_requires_bidirectional_subtyping AB
2207 same_placeholder_identity ABC
2214 literal_numeric_boxing A BC DE
2231 extension_interface_eligibility abC
2246 invalid_or_mismatched_input_arity a b c
2318 concrete_generic_slot_mismatch ab
2365 reject_noninheritable_type a b
2375 mapping_visited_or_invalid a B
2677 extend_inheritable_class AB
2803 member_index_current_snapshot ABC
2891 skip_instantiated_extend a B
3052 skip_abstract_or_generic_override aB C
3113 function_declaration_equivalence AB
3138 override_kind_or_name_mismatch a b
3227 both_generic_override AB
3251 interface_base_mapping AB
3330 common_specific_pair AB CD
3467 scoped_generic_inference_bound AbCD
3483 type_variable_scope_window aB
3600 singleton_top_sum AB
3624 greedy_placeholder_substitution AB
3758 missing_or_invalid_alias A b
3838 bypass_alias_substitution ab
3857 alias_depth_or_step_budget A b
3915 alias_target_identity A b c
4010 foreign_subtype_key a b
4027 unboxed_generic_top Ab
4180 enum_identity_mismatch a b c
4229 array_shape_and_invariant_payload AbcD
4239 varray_length_and_invariant_payload AbcD
4249 pointer_invariant_payload abC
4282 valid_generic_pair ABCD
4434 copyable_core_identity AB
4462 unusable_copy_bound a b
4475 fresh_generic_upper_bound AB
4577 extend_missing_or_wrong_arity a b
4667 nested_generic_composite aB
4976 failed_generic_constraint_and_mismatch aB
""",
)
contracts(
    "TypeCheckPattern",
    """
52 pattern_integer_context AB AC
67 pattern_float_context AB AC
119 builtin_constant_equality A B C D E
192 boxed_function_abi_result ABC
240 final_runtime_type_family A B C D E F G
253 unknown_function_input_overlap A B C D E F
303 runtime_tuple_pair AB
383 enum_pattern_qualifier A B
465 unresolved_enum_candidates aBc
646 enum_payload_zip_bounds AB
689 rune_pattern_string_coercion AB
787 specific_pattern_common_binding AB
""",
)
contracts(
    "PatternUsefulness",
    """
207 enum_constructor_mismatch a b
251 reject_invalid_pattern_type a b
329 conservative_disjointness_barrier A B c d
361 wildcard_tuple_specialization A BC
393 tuple_pattern_zip_bounds AB
428 constructor_pattern_zip_bounds AB
439 irrefutable_nonbottom_type_pattern aB
462 wildcard_arity_zip AB
597 single_irrefutable_row AB
614 empty_or_refutable_head A b
876 disjointness_excluded_families A B C D E F
892 sealed_local_package_identity AB
902 sealed_root_abstract_class a B
906 sealed_leaf_finality ab
910 reject_open_world_hierarchy A b C
935 integer_and_byte_pattern_kinds A B
940 typed_literal_mismatch ABc
""",
)
contracts(
    "TypeCheckMatchExpr",
    """
99 or_pattern_forbidden_binding A Bc
132 mixed_pattern_enum_exception ab
162 inconsistent_alternatives a b
298 synthesized_case_complete ABC
428 checked_selector_case_complete ABC
""",
)
contracts(
    "Assumption",
    """
107 direct_generic_recursion AB
118 recursive_non_nominal_bound aB
194 special_top_bounds A B
331 generic_reference_bound AB
342 resolvable_reference_bound A B
363 redundant_constraint a B
391 explicit_valid_bounds aB
""",
)
contracts(
    "MultiTypeSubstUtils",
    """
58 concrete_single_mapping Ab
257 nested_mapping_shape_mismatch a b
378 substitution_reduction_fixed_point A B
455 reject_foreign_nongeneric_mapping ab ac
520 valid_mapping_entry AB
582 proper_occurs_check aB
""",
)
contracts(
    "TypeCheckGeneric",
    """
71 usable_upper_bound_mapping Ab
149 type_or_enum_mapping_base A B
168 exposed_bound_member_call AB
181 nonempty_reference_targets Ab
253 retain_explicit_alias_arguments a B
290 source_constraint_diagnostic_site ABc
299 static_requirement_collection AB
365 missing_user_generic_constraint abc
484 static_property_pair AB
492 concrete_static_requirement_bypass ab
558 incomplete_or_bottom_instantiation A B
635 nested_inheritable_instantiation ABC
""",
)
contracts(
    "TyVarConstraintGraph",
    """
208 fresh_zero_indegree_solution AB
246 unique_substituted_edge AB
271 append_unique_loop_constraint AB
""",
)
contracts(
    "LocalTypeArgumentSynthesis",
    """
309 generic_result_grouping ABCDE
346 decompose_equal_arity_results ABC
376 inference_input_shape_error a Bc
530 available_instantiation_blames AB
639 lost_all_constraint_solutions aB
650 copyable_unification_escape AB
742 greedy_usable_lower_bound ABC
782 collect_valid_lower_constraint AB
893 greedy_final_or_concrete_leaf A bcde
913 ideal_numeric_replacement AB CD
1027 wrong_builtin_payload_count a b
1122 complete_or_partial_solution AB Ac
1146 diagnose_unbounded_variable ABC
1230 covered_variable_with_evidence Ab Ac
1302 strictly_better_inference_candidate Ab
1412 valid_concrete_solution abcde
""",
)
contracts(
    "TypeCheckCall",
    """
276 positional_fast_path_prefix AbC
388 implicit_trailing_named_adjustment aBC
412 excluded_variadic_field_operator abC
436 variadic_retry_eligibility aBC
441 invalid_variadic_function_shape A B C
454 positional_after_named_error ABc
588 variadic_ambiguity_diagnostic aBC
652 noncallable_lambda_target abc
771 generic_parameter_bound_equivalence ABC
794 shadowed_matching_signature AB AC
1034 imported_global_candidate_rank aBc aBD
1157 reject_interface_tie_break a b c d e
1185 incomparable_receiver_modes A b c
1577 delegating_constructor_reference AB AC
1642 ordinary_constructor_filter_skip a b c
1669 instance_receiver_filter_skip a b C
1705 intrinsic_tiebreak_shape_rejection a b C d e
2237 extend_generic_argument_mapping ABC
2299 object_or_enum_creation AB C
2349 nominal_noncreation_reference ABc
3032 clean_inference_no_mapping Abc
3227 primitive_argument_identity ABC
3267 foreign_variable_tail ABc
3327 invalid_call_instantiation a B c
3520 concrete_struct_type_arguments ABc
3563 failed_explicit_constraint ABCde
3659 mismatched_parameter_identity aBCd
3686 enclosing_struct_cache_dependency AB ACde
3707 class_this_result_signature ABC
4390 generic_owner_dispatch Ab AC AD
4503 abstract_construction_error Abc
4611 static_call_access a B C
4666 explicit_type_argument_checker aBC
5267 diagnosis_after_full_elimination aBC
""",
)
contracts(
    "CandidateSignatureCache",
    """
58 stable_cacheable_signature Abc
159 parameter_snapshot_equivalence ABCDE
180 implicit_named_tail_count ABC
""",
)
contracts(
    "TypeCheckAccess",
    """
250 test_package_extend_grant ABCD
341 nonprivate_test_member_grant AbCDE
369 unregulated_target_kind abcdef
646 nonmutating_receiver_exemption a b
762 implicit_mutable_access_exemption a b C D e
""",
)
contracts(
    "LookUpImpl",
    """
304 core_private_initializer_exception ABCDE ABCDF
""",
)
contracts(
    "TypeCheckExtend",
    """
130 permitted_extend_syntax A B C D
168 forbidden_core_extension AB AC
192 common_local_generic_extension aBC
236 extendable_nonextern_type Ab
272 reject_noninterface_inheritance a b
306 suppress_extend_map_update A b C
448 foreign_orphan_candidate ab
501 unusable_default_implementation a b
862 duplicate_extend_interface A B
889 external_member_only_extension aC BC
928 skip_mutable_inheritance_check a b
1046 immutable_index_assignment aB
1227 nonunique_inherited_interface A B
""",
)
contracts(
    "InheritanceChecker/StructInheritanceChecker",
    """
146 consistent_child_result ABC
486 visible_well_typed_extend aBC
627 skip_inherited_member a b C
849 visible_foreign_extend_pair abC
1204 compatible_interface_return AbD ACD
1487 inherited_static_generic_kind ABC
1813 heterogeneous_inheritance_conflict Abc
1880 inherited_or_valid_extension A B C
1904 invalid_or_recursive_extend a bC
1949 inherited_property_data_match Abc
2012 concrete_visible_accessor ABCDfG ABCEfG
2074 compare_matching_generics ABc
2084 interface_member_kind_rejection a bc
2266 missing_extended_default ab c
""",
)
contracts(
    "LegalityOfUsage/InitializationChecker",
    """
151 lexical_scope_containment A B C
188 uninitialized_member Ab
258 control_flow_terminator A B C
379 resolved_initialization_reference ABC
529 assignment_union_reuse A B
537 live_exit_recording Ab AC
796 initialized_or_synthetic_static_member A B
918 nonexceptional_return_exit aB
1046 immutable_or_repeated_assignment A bC D
1095 forbidden_member_write A bC
1227 constructor_related_receiver ABC
1238 nonmember_constructor_bypass A b c
1282 static_forward_reference ABC
1339 uninitialized_instance_field Abc
1433 inheritable_function_context ABCDEF
1464 premature_this_escape ABCd
1625 short_circuit_compound_write AB AC
1860 delegating_this_call ABC
2105 integer_range_iteration AbC
2196 exception_catch_family AB CD E
2264 reachable_catch_arm a B
2468 missing_noncommon_initializer ab
2504 skip_checked_or_common_constructor A Bc
2657 visible_inherited_storage ab
""",
)
contracts(
    "MacroCallResolve",
    """
105 reject_nonmacro_declaration a b
111 macro_package_provenance a b c
130 single_definition_signature Ab
144 two_definition_signature Abc
""",
)
contracts(
    "MacroEvaluation",
    """
110 nested_user_macro_identifier AbCde
336 annotated_macro_argument_refresh ABc
448 skip_nested_macro_arguments A B C
522 evaluable_invocation_status A B C
960 builtin_empty_argument_shape ABCD
1037 interpolation_envelope ABc
1275 invalid_macro_identifier AbcD Abce
""",
)
contracts(
    "MacroExpansion",
    """
392 abort_macro_expansion A B C D
""",
)
