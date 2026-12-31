"""Exactly one textual edit per independently assembled LLVM mutant."""

CLOSURES = frozenset(('capture', 'maskClosure', 'twice'))
HELPER = 'mapProbe'

# Function name, original instruction fragment, replacement.
MUTANTS = {
    'native_sign': ('nativeHigh', 'sext i32', 'zext i32'),
    'native_zero': ('nativeUnsigned', 'zext i32', 'sext i32'),
    'native_poison': ('wordSum', 'add i32', 'add nuw i32'),
    'native_guard': ('wordIndex', 'icmp uge i32 %n, 32', 'icmp uge i32 %n, 64'),
    'object_header': ('cellRead', 'ptr addrspace(1) %x, i32 2', 'ptr addrspace(1) %x, i32 1'),
    'object_overrun': ('cellRead', 'ptr addrspace(1) %x, i32 2', 'ptr addrspace(1) %x, i32 3'),
    'ticket_padding': ('ticketFlags', 'ptr %t, i32 0, i32 2', 'ptr %t, i32 0, i32 1'),
    'hash_lane': ('ticketHash', 'shl i64 %zextortrunc, 32', 'shl i64 %zextortrunc, 31'),
    'alignment': ('recordAdd', 'load i64, ptr %field, align 1', 'load i64, ptr %field, align 16'),
    'label_field': ('labelCode', 'ptr %x, i32 0, i32 2', 'ptr %x, i32 0, i32 1'),
    'string_start': ('byteLength', 'ptr %s, i32 0, i32 2', 'ptr %s, i32 0, i32 1'),
    'string_mismatch': ('sameBytes', 'icmp ne i32 %0, %1', 'icmp eq i32 %0, %1'),
    'hasher_word': ('hashPair', 'null, i64 %y, ptr', 'null, i64 %x, ptr'),
    'lookup_key': ('lookupNext', 'add i64 %k, 1', 'add i64 %k, 2'),
    'lookup_fallback': ('lookupKey', 'store i32 -1,', 'store i32 0,'),
    'lookup_payload': ('lookupKey', 'ptr %call.sret, i32 0, i32 1', 'ptr %call.sret, i32 0, i32 0'),
    'probe_compare': (HELPER, 'icmp eq i64 %key, %15', 'icmp ne i64 %key, %15'),
    'probe_hash': (HELPER, 'lshr i64 %key, 32', 'lshr i64 %key, 31'),
    'closure_capture': ('maskClosure', 'xor i64 %and, %b', 'xor i64 %and, %m'),
    'closure_apply': ('twice', 'mul i64 %v1, 3', 'mul i64 %v, 3'),
    'signed_shift': ('signedHigh', 'ashr i64', 'lshr i64'),
    'unsigned_shift': ('unsignedHigh', 'lshr i64', 'ashr i64'),
    'high_half': ('upperHalf', 'lshr i64 %x, 32', 'lshr i64 %x, 16'),
    'wide_guard': ('rightMask', 'icmp uge i16 %n, 64', 'icmp ugt i16 %n, 64'),
    'niche_null': ('nicheFlip', '%0 = icmp eq ptr addrspace(1)', '%0 = icmp ne ptr addrspace(1)'),
    'option_offset': ('optMask', 'ptr %x, i32 0, i32 1', 'ptr %x, i32 0, i32 0'),
    'union_offset': ('sigValue', '%enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 4',
                     '%enum.field.ptr = getelementptr inbounds i8, ptr %x, i32 3'),
    'enum_case': ('phaseScore', 'i32 2, label %bb5', 'i32 2, label %bb4'),
    'loop_stride': ('strideMix', 'icmp sle i32', 'icmp slt i32'),
    'loop_product': ('steps', 'mul i32 %2, 3', 'mul i32 %2, 2'),
    'min_divisor': ('divTest', 'store i8 -128,', 'store i8 127,'),
    'catch_value': ('tryLeft', 'store i32 -8,', 'store i32 -9,'),
    'finally_update': ('tryTwice', 'add i8 %8, 3', 'add i8 %8, 0'),
    'handler_branch': ('tryQuot', 'label %bb10, label %bb9', 'label %bb9, label %bb10'),
}
