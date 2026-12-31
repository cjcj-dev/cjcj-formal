from core import *

def prove():
    b=Body('cjlint/RatchetDiff','computeRatchetDiff')
    b.need('baselineCounts[fp] = (baselineCounts.get(fp) ?? 0) + 1','remaining[fp] = count',
           'let credit = remaining.get(fp) ?? 0','remaining[fp] = credit - 1','else { newFindings.add(finding)',
           'resolved += left')
    base,seen,left,new=Ints('baseline seen credit added')
    used=b.expr(r'if \((credit [^)]*)\)',{'credit':left})
    sub=b.expr(r'remaining\[fp\] = (credit . \d+)',{'credit':left})
    nxt=If(used,sub,left)
    added=If(used,new,new+1)
    inv=And(nonneg(base,seen,left,new),seen<MAX,left==If(base>seen,base-seen,0),new==If(seen>base,seen-base,0))
    b.check('ratchet_credit_inductive_step',inv,nxt,If(left>=0,sub,left),
            lambda v:v==If(base>seen+1,base-seen-1,0),'spend exhausted credit')
    b.check('ratchet_excess_inductive_step',inv,added,If(left>1,new,new+1),
            lambda v:v==If(seen+1>base,seen+1-base,0),'emit on last credit')
    b.check('ratchet_conservation',inv,(nxt,added),(left,added),
            lambda v:base+v[1]==seen+1+v[0],'retain spent credit')
    b.check('ratchet_no_new_and_resolved_same_key',inv,(nxt,added),(nxt,new+1),
            lambda v:Or(v[0]==0,v[1]==0),'emit even after credit')
    key,other,otherLeft=Ints('key other otherLeft')
    b.check('ratchet_unrelated_bucket_isolation',And(inv,key!=other,nonneg(otherLeft)),
            If(And(used,key==other),sub,otherLeft),If(used,sub,otherLeft),
            lambda v:v==otherLeft,'update unrelated fingerprint')
    f=Body('cjlint/RatchetDiff','replaceLineNumbersAfterMarker')
    i,m,n,k,d=Ints('i markerLen size k digit')
    fits=f.expr(r'var matched = (i .+? bytes.size)',{'i':i,'mLen':m,'bytes.size':n})
    f.need('for (k in 0..mLen)','bytes[i + k]','i += mLen','if (sawDigit) { out.add(35) }')
    pre=And(nonneg(i,n,k,m),i<n,k<m,i+m<=MAX)
    f.check('ratchet_marker_window_safety',pre,fits,i+m<=n+1,lambda v:Implies(v,i+k<n),'allow one byte past end')
    digit=f.expr(r'while \((i < bytes.size && [^)]*)\)',{'i':i,'bytes.size':n,'bytes[i]':d})
    f.check('ratchet_mask_decimal_span',And(nonneg(i,n,d),d<256),digit,And(i<n,d>=48,d<57),
            lambda v:v==And(i<n,d-48>=0,d-48<10),'exclude nine')
    f=Body('cjlint/ChangedLines','addPatch')
    f.need('if (line.startsWith("diff --git ")) { path = "" inHunk = false',
           'else if (!inHunk && line.startsWith("+++ "))','inHunk = true','if (path.isEmpty()) { continue }')
    start,count,line,shift=Ints('first count line shift')
    extent=f.expr(r'add\(\(first, (.+?)\)\)',{'first':start,'count':count})
    drop=f.expr(r'if \((count [^)]*)\)',{'count':count})
    hunk=And(nonneg(start,count,line),start+count<=MAX)
    f.check('hunk_deletion_has_no_interval',hunk,Not(drop),count>=0,lambda v:v==(extent>start),'store deletion hunk')
    f.check('hunk_end_monotone_in_count',And(hunk,shift>0,start+count+shift<=MAX),
            substitute(extent,(count,count+shift)),extent,lambda v:v>extent,'reuse old end')
    g=Body('cjlint/ChangedLines','contains')
    def inside(a,h,x):
        return g.expr(r'if \((first .+? end)\)',{'first':a,'end':h,'finding.begin.line':x})
    g.need('ranges.get(finding.file)','for ((first, end) in intervals)','return true','return false')
    hit=inside(start,extent,line)
    g.check('changed_half_open_cardinality',hunk,hit,And(line>=start,line<=extent),
            lambda v:v==And(line-start>=0,line-start<count),'include exclusive end')
    relocated=And(hunk,start+shift>=0,line+shift>=0,extent+shift<=MAX,line+shift<=MAX)
    g.check('changed_translation_invariance',relocated,inside(start+shift,extent+shift,line+shift),
            inside(start+shift,extent,line+shift),lambda v:v==hit,'forget upper translation')
    g.check('changed_adjacent_hunks_partition',And(hunk,shift>=0,extent+shift<=MAX),
            Or(hit,inside(extent,extent+shift,line)),Or(hit,inside(extent+1,extent+shift,line)),
            lambda v:v==inside(start,extent+shift,line),'skip first adjacent line')
    f=Body('cjlint/Report','normalizeFindings')
    f.need('if (a.fileID != b.fileID)','if (left.file != right.file)','if (a.line != b.line) { return a.line.compare(b.line) }',
           'return a.column.compare(b.column)','stable: true')
    a,c,col,col2=Ints('a c col col2')
    # Same file, nonzero positions, columns unchanged by a common line shift.
    lt=lambda x,y:If(x!=y,x<y,col<col2)
    f.check('diagnostic_line_order_preserved',And(nonneg(a,c,col,col2,a+shift,c+shift)),
            lt(a+shift,c+shift),lt(a+shift,c),lambda v:v==lt(a,c),'shift only first line')
    f=Body('cjlint/Controls','directives')
    depth=Int('depth')
    f.need('if (start) { stack.add(directive) } else if (end) { if (!stack.isEmpty())',
           'stack.remove(at: stack.size - 1)','first.end = directive.line; output.add(first)')
    pop=f.num(r'stack.size - (\d+)')
    valid=f.expr(r'if \((first.line [^)]*)\)',{'first.line':a,'directive.line':c})
    f.check('nested_ignore_lifo',depth>0,depth-pop,IntVal(0),lambda v:And(v>=0,v+1==depth),'remove outermost directive')
    f.check('ignore_pair_positive_span',nonneg(a,c),valid,a<=c,lambda v:v==(c-a>=1),'pair directives on same line')
    f=Body('cjlint/Controls','retain')
    rule,path,column,lineEq,hasColumn=Bools('rule path column lineEq hasColumn')
    suppressed=f.expr(r'if \((directive.rules.contains.+?)\) \{ return false',{'directive.rules.contains(id)':rule,
                      'finding.begin.line':line,'directive.line':a,'directive.end':c})
    scope=And(nonneg(a,c,line),a>0,Or(c==0,c>a))
    f.check('ignore_region_exact_scope',And(scope,c>0),suppressed,And(rule,line>=a,line<=c),
            lambda v:v==And(rule,a<=line,line<c),'include end comment')
    f.check('ignore_single_line_locality',And(scope,c==0),suppressed,And(rule,line>=a),
            lambda v:v==And(rule,line==a),'leak into later lines')
    f.check('ignore_rule_isolation',And(scope,Not(rule)),suppressed,Or(suppressed,line==a),
            lambda v:Not(v),'ignore rule on directive line')
    skip=f.expr(r'if \((!column.isEmpty.+?)\) \{ continue',{'column.isEmpty()':Not(hasColumn),
                'column != finding.begin.column.toString()':Not(column)})
    f.need('if (matchesExcludedPath(finding.file, path) && line == finding.begin.line.toString()) { return false }')
    f.check('exclusion_optional_column',[],And(Not(skip),path,lineEq),And(path,lineEq),
            lambda v:v==And(path,lineEq,Implies(hasColumn,column)),'drop column filter')
    f=Body('cjlint/Main','loadRules')
    selected,ported,resolved,data=Bools('selected ported resolved data')
    missing=f.expr(r'if \((selected.contains.+?)\) \{ missing',{'selected.contains(id)':selected,
              'portedRuleIds.contains(id)':ported,'resolvedTypeRuleIds.contains(id)':resolved,'dataflowRuleIds.contains(id)':data})
    f.check('rule_selection_backend_coverage',[],Not(missing),Not(And(selected,Not(ported))),
            lambda v:v==Implies(selected,Or(ported,resolved,data)),'omit type and dataflow backends')
    f=Body('cjlint/Reference','diagnosticLevel')
    cases=re.findall(r'case "(.*?)" => "(\w+)"',f.body)
    default=f.match(r'case _ => "(\w+)"')[1]
    # Intern each distinct case label. All other strings fall in the default class.
    idx=Int('ruleIndex')
    table={k:i for i,(k,_) in enumerate(cases)}
    console=Body('cjlint/Report','Finding.console')
    gate,yes,no=console.match(r'diagnosticLevel\(kind\) == "(\w+)"\) \{ "(\w+)" \} else \{ "(\w+)"').groups()
    mandatory=BoolVal(default==gate)
    for key,level in reversed(cases):
        mandatory=If(idx==table[key],level==gate,mandatory)
    error=If(mandatory,yes=='error',no=='error')
    f.check('severity_mandatory_dispatch',And(idx>=0,idx<len(cases)),error,And(error,idx!=0),
            lambda v:v,'remove first mandatory rule')
    console.check('severity_default_warning',Or(idx<0,idx>=len(cases)),error,Not(error),
                  lambda v:Not(v),'swap severity labels')
    f=Body('cjlint/Main','run')
    encoding,frontend,regression=Bools('encoding frontend regression')
    f.need('outputFindings = ratchet.newFindings','ratchetFailed = !ratchet.newFindings.isEmpty()')
    failure=f.expr(r'return if \((invalidEncoding .+?)\)',{'invalidEncoding':encoding,'frontendSucceeded':frontend,'ratchetFailed':regression})
    f.check('ratchet_clean_exit_contract',[],failure,Or(encoding,Not(frontend)),
            lambda v:Not(v)==And(Not(encoding),frontend,Not(regression)),'omit ratchet failure')
