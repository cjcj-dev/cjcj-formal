from core import *

def prove():
    path='cjfmt/Document'
    f=Body(path,'Renderer.render')
    ind,amt,w,col,size,tail,first=Ints('indent amount width column flatSize suffix first')
    flat,literal=Bools('flat literal')
    pre=And(nonneg(ind,amt,w,col,size,tail,first),ind+amt*2<=MAX,col+size+tail+first+1<=MAX)
    nest=f.expr(r'case 2 => render\(doc.children\[0\], (.+?), flat',{'indent':ind,'doc.amount':amt})
    f.check('nest_strict_indent_growth',And(pre,amt>0),nest,ind-amt,lambda v:v>ind,'subtract nest amount')
    collector=Body(path,'FillCollector.collect')
    extra=collector.expr(r'case 2 => collect\(doc.children\[0\], (.+?), protection',{'indent':ind,'doc.amount':amt})
    collector.check('fill_nested_indent_matches_renderer',pre,substitute(extra,(ind,extra)),extra,
                    lambda v:v==substitute(nest,(ind,nest)),'skip inner nest')
    f.need('let remaining = width - if (lineStart) { pendingIndent } else { column }')
    fits=f.expr(r', (flat \|\| flatSize.+?), suffix:',{'flat':flat,'flatSize(doc.children[0], remaining)':size,
               'inlineWidth(suffix)':tail,'remaining':w-col})
    f.check('group_fit_reserves_suffix',And(pre,Not(flat)),fits,size<=w-col,
            lambda v:Implies(v,col+size+tail<=w),'omit trailing width')
    f.check('group_exact_fit_stays_flat',And(pre,col+size+tail==w),fits,size+tail<w-col,
            lambda v:v,'strict fit')
    f.check('nested_flat_group_no_reflow',And(pre,flat),fits,size+tail<=w-col,
            lambda v:v,'discard enclosing mode')
    choice=f.expr(r'if \((current \+ 1 .*?)\) \{',{'current':col,'first':first,'width':w,'doc.value == "literal"':literal})
    f.check('choice_break_for_fitting_rhs',And(pre,first<=w),choice,col+first>w,
            lambda v:v==(col+1+first>w),'omit separating space')
    f.check('oversize_literal_no_futile_break',And(pre,literal,first>w),choice,col+first+1>w,
            lambda v:Not(v),'drop literal exception')
    f=Body(path,'Renderer.append')
    tab=f.expr(r'column = (\(column / .+?\) \* \d+)',{'column':col})
    f.check('tab_stop_alignment',And(nonneg(col),col<=MAX-8),tab,col+8,
            lambda v:And(v%8==0,v>col,v<=col+8),'constant tab advance')
    f.check('tab_stop_block_invariance',And(pre,col/8==ind/8),substitute(tab,(col,ind)),ind+8,
            lambda v:v==tab,'skip rounding to tab stop')
    f.need('if (lineStart) { result.add(spaces(pendingIndent)); column = pendingIndent; lineIndent = pendingIndent; lineStart = false }',
           'result.add(value)','column += Unicode.DisplayWidth(tabs[i])')
    start=Bool('start')
    f.check('first_leaf_consumes_pending_indent_once',And(pre,ind+size+tail<=MAX),
            If(start,ind,col)+size+tail,If(start,ind,col)+size+tail+If(start,ind,0),
            lambda v:v-size-tail==If(start,ind,col),'do not clear lineStart')
    f=Body(path,'Renderer.flatSize')
    f.need('total += flatSize(child, remaining - total)','if (total > remaining) { break }')
    sentinel=f.num(r'return width \+ (\d+)')
    f.check('hard_break_never_fits',pre,w+sentinel,w,lambda v:v>w-col,'remove overflow sentinel')
    # Two finite children, with early exit. The observable predicate is fit.
    stop=f.expr(r'if \((total .+? remaining)\)',{'total':size,'remaining':w-col})
    f.check('flat_prefix_early_stop_sound',pre,If(stop,size,size+tail),If(size>=w-col,size,size+tail),
            lambda v:(v<=w-col)==(col+size+tail<=w),'stop on equality')
    f=Body(path,'Renderer.renderFill')
    o,p,l,b,q,k=Ints('overflow penalty lines bestOverflow bestPenalty bestLines')
    better=f.expr(r'if \((costOverflow .+?)\) \{',{'costOverflow':o,'costPenalty':p,'costLines':l,
          'bestOverflow':b,'bestPenalty':q,'bestLines':k})
    cost=nonneg(o,p,l,b,q,k)
    f.check('fill_overflow_dominates_penalty',And(cost,o!=b),better,Or(o<b,p<q),
            lambda v:v==(o<b),'accept cheaper overflowing candidate')
    f.check('fill_penalty_dominates_lines',And(cost,o==b,p!=q),better,l<=k,
            lambda v:v==(p<q),'skip penalty comparison')
    f.check('fill_equal_cost_prefers_later_break',And(cost,o==b,p==q),better,l<k,
            lambda v:v==(l<=k),'keep earlier equal candidate')
    f.need('max(0, endColumn - width) + overflow[end + 1]','ends[start] = end + 1','next = ends[next]')
    f.check('fill_suffix_overflow_lower_bound',And(pre,cost,o+w+size<=MAX),
            If(size>w,size-w,0)+o,size-w+o,lambda v:And(v>=o,(v==o)==(size<=w)),'remove max zero')
    i,j,n=Ints('i j count')
    end=f.expr(r'ends\[start\] = (end . \d+)',{'end':j})
    f.check('fill_reconstruction_progress',And(i>=0,i<=j,j<n),end,j,
            lambda v:And(i<v,v<=n),'store last item not next start')
    cap=f.num(r'if \(transitions > (\d+)\)')
    dispatch=f.expr(r'if \((transitions <= \d+)\)',{'transitions':i})
    f.check('fill_budget_no_partial_table',i>=0,dispatch,i<=cap+1,lambda v:Implies(v,Not(i>cap)),'allow one aborted transition')
    f.need('breaks.add(i); position = items[i].indent','else { position += space }','position += items[i].width')
    greedy=f.expr(r'if \((i > 0 && position .+? width)\) \{',{'i':i,'position':col,'space':first,'items[i].width':size,
                  '(if (i + 1 == count) { tail } else { 0 })':If(i+1==n,tail,0),'width':w})
    last=And(pre,i>0,i+1==n,ind+size+tail<=w)
    f.check('greedy_last_item_bound_when_break_feasible',last,greedy,col+first+size>w,
            lambda v:If(v,ind,col+first)+size+tail<=w,'omit final suffix')
    f.check('greedy_no_early_tail_charge',And(pre,i>0,i+1<n),greedy,col+first+size+tail>w,
            lambda v:v==(col+first+size>w),'charge tail on every item')
    f=Body('cjfmt/Frontend','sameProgram')
    # Universal position in each sequence. A differing position witnesses rejection.
    kind,key,shape,comments,directives,parsed=Bools('kind key shape comments directives parsed')
    f.need('if (!other.valid)','if (shape.size != other.shape.size)','if (shape[i] != other.shape[i])',
           'if (commentsBefore.size != commentsAfter.size)','if (commentsBefore[i] != commentsAfter[i])',
           'if (directiveLines() != other.directiveLines())','if (before.size != after.size)','for (i in 0..before.size)')
    mismatch=f.expr(r'if \((before\[i\].+?)\) \{',{'before[i].token.kind != after[i].token.kind':Not(kind),
                    'tokenKey(before[i]) != other.tokenKey(after[i])':Not(key)})
    filters=[parsed,shape,comments,directives,i==n,Not(mismatch)]
    accepted=And(*filters)
    f.check('accepted_token_stream_pointwise',And(nonneg(i,n),i>0),accepted,And(*filters[:-1],kind),
            lambda v:Implies(v,And(kind,key)),'ignore token key')
    f.check('accepted_no_trailing_token',nonneg(i,n),accepted,And(*filters[:4],i<=n,Not(mismatch)),
            lambda v:Implies(v,i==n),'allow extra output tokens')
    f.check('accepted_ignore_attachments_preserved',[],accepted,And(*filters[:3],*filters[4:]),
            lambda v:Implies(v,directives),'omit directive line comparison')
    f.check('accepted_comment_sequence_preserved',[],accepted,And(*filters[:2],*filters[3:]),
            lambda v:Implies(v,comments),'drop comment comparisons')
    f=Body('cjfmt/Frontend','directiveLines')
    same=Bool('same')
    right=f.expr(r'while \((last \+ 1 .+?)\) \{',{'last':j,'tokens.size':n,'tokens[last + 1].token.Begin().line == line':same})
    left=f.expr(r'while \((first > 0 .+?)\) \{',{'first':i,'tokens[first - 1].token.End().line == line':same})
    f.check('directive_expansion_bounds',And(i>=0,i<=j,j<n),And(Implies(left,i-1>=0),Implies(right,j+1<n)),
            And(Implies(left,i-1>=0),Implies(And(j<n,same),j+1<n)),lambda v:v,'check current instead of next')
