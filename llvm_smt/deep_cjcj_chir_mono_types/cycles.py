"""Finite model of the SCC implementation versus nonempty path closure."""

from engine import *
import operator

source = body(R, "TarjanSCC").need(
    "uState.index=ctx.index",
    "uState.lowlink=ctx.index",
    "ctx.index++",
    "ctx.stack.add(u)",
    "vState.onStack&&",
    "uState.lowlink=vState.index",
    "TarjanSCC(ctx,v)",
    "uState.lowlink=lowlink",
    "refEq(ctx.stack[last],u)&&!edges.members.contains(u.objectId)",
    "ctx.states[w.objectId].onStack=false",
    "if(refEq(w,u)){break}",
    "ctx.sccs.add(SubGraph(subVertices))",
)
body(R, "StronglyConnectedComponents").need(
    "vertexOrder.contains(vertex.objectId)&&!ctx.states.contains(vertex.objectId)",
    "TarjanSCC(ctx,vertex)",
)
ops = {"<": operator.lt, "==": operator.eq, ">": operator.gt}
back = ops[source.take(r"vState.index([<=>]+)uState.lowlink")]
down = ops[source.take(r"if\(lowlink([<=>]+)uState.lowlink")]
root = ops[source.take(r"if\(uState.lowlink([<=>]+)uState.index")]
vertices = range(3)


def components(bits, mut=""):
    def edge(i, j):
        return bits & (1 << (3 * i + j))

    ix, lo, stack = {}, {}, []
    result = 0

    def dfs(i):
        nonlocal result
        ix[i] = lo[i] = len(ix)
        stack.append(i)
        for j in vertices:
            if not edge(i, j):
                continue
            if j in ix:
                if (j in stack or mut == "popped") and back(ix[j], lo[i]) and mut != "back":
                    lo[i] = ix[j]
            else:
                dfs(j)
                if down(lo[j], lo[i]) and mut != "child":
                    lo[i] = lo[j]
        if root(lo[i], ix[i]):
            if stack[-1] == i and (not edge(i, i) or mut == "self") and mut != "singleton":
                stack.pop()
                return
            group = []
            while True:
                group.append(stack.pop())
                if group[-1] == i:
                    break
            for x in group:
                for y in group:
                    result |= 1 << (3 * x + y)

    for i in vertices:
        if i not in ix:
            dfs(i)
    return result


# Compile all input graphs to a shared decision DAG. No assumption of acyclicity.
graph = bv("edges", 9)


def edge(i, j):
    return Extract(3 * i + j, 3 * i + j, graph) == 1


def compile_scc(mut):
    table = [components(i, mut) for i in range(512)]
    for bit in range(9):
        test = Extract(bit, bit, graph) == 1
        table = [
            (
                a
                if isinstance(a, int) and isinstance(b, int) and a == b
                else If(
                    test, val(b, 9) if isinstance(b, int) else b, val(a, 9) if isinstance(a, int) else a
                )
            )
            for a, b in zip(table[::2], table[1::2])
        ]
    return table[0]


def closure(adj):
    for k in vertices:
        adj = [[Or(adj[i][j], And(adj[i][k], adj[k][j])) for j in vertices] for i in vertices]
    return adj


reach = closure([[edge(i, j) for j in vertices] for i in vertices])
target = Concat(
    *[
        If(And(reach[i][j], reach[j][i]), val(1, 1), val(0, 1))
        for i in reversed(vertices)
        for j in reversed(vertices)
    ]
)
actual = compile_scc("")
for name, mutation, mask, pre in [
    ("self_loop_retained", "self", 1, And(edge(0, 0), Not(edge(0, 1)), Not(edge(0, 2)))),
    ("finite_singleton_excluded", "singleton", 273, Not(Or(*[reach[i][i] for i in vertices]))),
    ("backedge_recovers_pair", "back", 10, And(edge(0, 1), edge(1, 0))),
    ("lowlink_crosses_child", "child", 68, And(edge(0, 1), edge(1, 2), edge(2, 0))),
    ("partition_equals_mutual_reachability", "popped", 511, True),
]:
    proof(
        source,
        "tarjan_" + name,
        actual,
        compile_scc(mutation),
        lambda z: (z & mask) == (target & mask),
        {
            "self": "ignore self arc",
            "singleton": "emit acyclic singleton",
            "back": "ignore active backedge",
            "child": "suppress child lowlink",
            "popped": "follow completed vertex",
        }[mutation],
        pre,
    )


def graph_rules():
    s = body(R, "AddField").need(
        "field.IsStruct()||field.IsEnum()",
        "AddArc(owner,field)",
        "field is TupleTy",
        "AddField(owner,arg)",
    )
    good, free, ref, nominal, tuple_, nested = Bools("good free ref nominal tuple nested")
    skip = s.guard(
        "!Ty.IsTyCorrect",
        {"Ty.IsTyCorrect(field)": good, "field.HasGeneric()": free, "field is RefEnumTy": ref},
    )
    arc = And(Not(skip), Or(nominal, And(tuple_, nested)))
    obligations(
        s, "value_graph", arc, [("no_ref_enum_edge", Not(ref), ref), ("no_open_field", Not(free), free)]
    )
    proof(
        s,
        "tuple_exposes_embedded_cycle",
        arc,
        flip(arc, nested, BoolVal(False)),
        lambda r: Implies(And(Not(skip), tuple_, nested), r),
        "drop tuple traversal",
        Not(nominal),
    )
    s = body(R, "AddFields").need(
        "if(owner.HasGeneric()){return}",
        "tm.GetInstantiatedTy(ty,subst)",
        "member.astKind==ASTKind.VAR_DECL&&!member.TestAttr(Attribute.STATIC)",
    )
    static = Bool("static")
    emit = And(Not(free), Not(static), good, nominal)
    obligations(
        s,
        "instantiated_field",
        emit,
        [("no_static_storage", Not(static), static), ("closed_owner", Not(free), free)],
    )
    s = body(R, "PeekEnumToBox").need("edges.values.size>maxInDegree", "maxInDegree=edges.values.size")
    a, b, c = bvs("degree0 degree1 degree2", 4)

    def choose(tie=False):
        pos, best = val(INVALID), val(0, 4)
        for i, d in enumerate([a, b, c]):
            take = UGE(d, best) if tie else UGT(d, best)
            pos, best = If(take, val(i), pos), If(take, d, best)
        return pos

    proof(
        s,
        "scc_first_maximal_enum_in_local_order",
        choose(),
        choose(True),
        lambda z: z == 0,
        "replace greater by greater-or-equal",
        And(UGT(a, 0), a == b, UGE(a, c)),
    )
    proof(
        s,
        "scc_enum_positive_degree_required",
        choose(),
        choose(True),
        lambda z: (z == INVALID) == And(a == 0, b == 0, c == 0),
        "allow zero-degree candidates",
    )
    s = body(R, "RemoveVertex").need(
        "for(inEdge in InEdges(enumDecl))",
        "edges.Remove(enumDecl)",
        "outEdges.remove(enumDecl.objectId)",
        "vertexOrder.remove(enumDecl.objectId)",
    )

    def after(drop_in, drop_out):
        return closure(
            [
                [And(edge(i, j), Or(not drop_in, j != 0), Or(not drop_out, i != 0)) for j in vertices]
                for i in vertices
            ]
        )

    cut = after(True, True)
    proof(
        s,
        "boxed_vertex_unreachable",
        cut,
        after(False, True),
        lambda adj: allof(Not(adj[i][0]) for i in vertices),
        "leave incoming arcs",
    )
    proof(
        s,
        "boxed_vertex_no_descendants",
        cut,
        after(True, False),
        lambda adj: allof(Not(adj[0][i]) for i in vertices),
        "leave outgoing arcs",
    )
    s = body(R, "PerformRecursiveTypesElimination").need(
        "refEq(declTy,incoming)){UpdateMemberVariableTy",
        "scc.RemoveVertex(ty)",
        "scc.StronglyConnectedComponents()",
    )
    x, y = bvs("declTy incoming")
    proof(
        s,
        "catalog_shared_ast_not_rewritten",
        And(good, x == y),
        good,
        lambda r: Implies(r, x == y),
        "omit declaration identity check",
    )
    s = body(R, "checkAndUpdateDeclTyWithNewTy").need(
        "if(SameTy(elemTy,specifiedTy))",
        "vec.add(newTy)",
        "vec.add(elemTy)",
        "GetTupleTy(vec.toArray())",
    )
    boxed = bv("boxed")
    proof(
        s,
        "direct_tuple_boxing_preserves_unrelated_field",
        If(x == y, boxed, x),
        boxed,
        lambda r: Implies(x != y, r == x),
        "box nonmatching element",
    )


graph_rules()
