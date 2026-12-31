"""Stack evaluation of eager subexpressions, including external call boundaries."""
from extract import LEAVES


def materialize(reg,key):
    """Give nested calls independent environment snapshots and expose their inputs.

    Do not hoist lazy operands out of their branches. The match IR is already a
    backward mux chain, not a sequential program of eagerly executed arms.
    """
    if reg.kind in ("match","range-step","catalog","copy"):
        return reg
    # These independent laws address slots in the original region directly.
    if key in {"singleLink","TaskContext.freshId","CompletionSpan.init","ArtifactIndex.addOneTargetDeps",
               "verifyModuleConfigPost","BoundedFileLogger.printLogs"}:
        return reg
    code=[]
    destinations={}
    serial=0

    def assign(dst,rhs,line,out):
        result=["ref",len(code)]
        code.append((dst,rhs,line,out))
        return result

    def lower(e,line,eager=True):
        nonlocal serial
        op=e[0]
        if op=="ref":
            return destinations[e[1]]
        if op in LEAVES:
            return e
        children=[lower(child,line,eager and not (op in ("&&","||","choose")))
                  for i,child in enumerate(e[1:])]
        if not eager:
            return [op,*children]
        if op.startswith(("send:","call:")) or op=="invoke":
            # Positions and named ports are observable even for Unit functions.
            # Callee identifiers are selectors, never numbers derived from source.
            serial+=1
            ports=[]
            for i,v in enumerate(children):
                label="receiver" if i==0 and op.startswith("send:") else str(i)
                if v[0].startswith("named:"):
                    label=v[0][6:]
                    v=v[1]
                ports.append(assign(f"call {serial} {op} {label}",v,line,True))
            if op in ("call:Int64","call:UInt64","call:UIntNative","call:Int32","call:UInt32",
                      "call:Int16","call:UInt16","call:Int8","call:UInt8"):
                return [op,*ports]
            # The implicit state argument distinguishes successive calls to the
            # same procedure (allocation, I/O, time, mutable receivers).
            return [op,["in","@state."+str(serial)],*ports]
        return [op,*children]

    for i,(dst,rhs,line,out) in enumerate(reg.code):
        term=lower(rhs,line)
        destinations[i]=assign(dst,term,line,out)
    reg.code=code
    return reg
