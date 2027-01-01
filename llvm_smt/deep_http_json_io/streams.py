"""Tar number formats, zlib step contracts and single-consumer accounting."""
from core import *

def models():
    tar()
    zlib()
    actors()

def fold256(word,width,shift,negative=False):
    acc=bv(-1 if negative else 0)
    for i in reversed(range(width)):
        acc=(acc<<shift)|wide(byte(word,i))
    return acc

def tar():
    f='compress/tar/parse'
    shift=uint(re.search('BYTE_SIZE = (\\d+)',source(f))[1])
    b=Body(f,'parsePositive').need('var value: Int64 = 0','buffer.iterator().skip(1)','value = (value << BYTE_SIZE) | Int64(b)','return value')
    word=BitVec('magnitude',88)
    b.check('tar_gnu_positive_representable',ULE(word,MAX),lambda m:
        wide(fold256(word,11,shift-int(m)),88)==word,'advance by seven bits')
    b=Body(f,'parseNegative')
    count=b.num('extraBytes = buffer.size - #')
    fill=b.num('if (buffer[i] != #)')
    sign=b.num('buffer[extraBytes] & #)')
    b.need('var u: UInt64 = UInt64.Max','u = (u << BYTE_SIZE) | UInt64(buffer[i])')
    neg=BitVec('negative',96)
    b.check('tar_gnu_negative_extension',byte(neg,11)==255,lambda m:
        And(*[byte(neg,i)==fill for i in range(count,12)],(byte(neg,count-1)&(sign>>int(m)))!=0)==
        And(neg<0,SignExt(32,low(neg,64))==neg),'inspect second-highest sign bit')
    f='compress/tar/tar_reader'
    b=Body(f,'calculateDataBlockPadding').need('(TAR_BLOCK_SIZE - (size % TAR_BLOCK_SIZE)) % TAR_BLOCK_SIZE')
    block=int(re.search('TAR_BLOCK_SIZE = (\\d+)',source('compress/tar/tar_header_buffer'))[1])
    size,read,remain,cap=Ints('size read remain capacity')
    def padding(m):
        p=block-size%block
        if not m: p=p%block
        return And(between(p,0,511),(size+p)%512==0)
    b.check('tar_minimal_block_padding',between(size,0,MAX),padding,'omit outer remainder')
    b=Body(f,'parseInt64')
    factor=b.num('if (result > (Int64.Max - d) / #)')
    base=b.num('result = result * # + d')
    digit=Int('digit')
    b.check('tar_pax_decimal_representability',And(between(size,0,MAX),between(digit,0,9)),lambda m:
        (size<=(MAX-(0 if m else digit))/factor)==(size*base+digit<=MAX),'omit digit from threshold')
    b=Body(f,'mergePaxGlobalData').need('nextPaxGlobalDataBytes -= oldValue.size','else { nextPaxGlobalDataBytes += key.size','nextPaxGlobalDataBytes += value.size','nextPaxGlobalDataBytes > MAX_PAX_GLOBAL_DATA_BYTES')
    old,new,key,others=Ints('old new key others')
    exists=Bool('exists')
    b.check('tar_pax_replace_accounting',And(old>=0,new>=0,key>0,others>=0,size==others+If(exists,key+old,0),size+key+new<=MAX),lambda m:
        size+If(exists,0 if m else -old,key)+new==others+key+new,'retain overwritten value charge')
    b=Body(f,'read').need('remainingDataSize > outBuf.size','outBuf.size } else { remainingDataSize','readSize == 0','throw TarException','remainingDataSize -= readSize','if (remainingDataSize == 0) { finishAndSkipPadding()')
    requested=If(remain>cap,cap,remain)
    b.check('tar_partial_read_completion',And(cap>0,remain>0,between(read,1,requested)),lambda m:
        And(between(remain-read,0,remain-1),((remain-(requested if m else read))==0)==(read==remain)),'debit requested length')
    b=Body(f,'finishAndSkipPadding').need('if (finished) { return }','if (paddingSize > 0) { skipExactly(paddingSize) } finished = true')
    done=Bool('done')
    b.check('tar_finish_idempotent',between(size,0,block-1),lambda m:
        If(And(Not(done),size>0),size,0)+If(And(Not(done),m),size,0)==If(done,0,size),'skip finished store')

def zlib():
    f='compress/zlib/zlib_stream'
    b=Body(f,'CompressOutputStream.write').need('singleInLen = min(inBuf.size, MAX_BUFFER_LENGTH_IN)','inBufCursor += singleInLen','outBufCursor == outBuf.size','flushOutBuf()','singleOutLen = min(outBuf.size - outBufCursor, MAX_BUFFER_LENGTH_OUT)','outBufCursor += deflater.deflate','singleInLen = min(inBuf.size - inBufCursor, MAX_BUFFER_LENGTH_IN)')
    cin,cout=[uint(re.search('MAX_BUFFER_LENGTH_'+side+r': Int64 = (\w+)',source(f))[1]) for side in ['IN','OUT']]
    i,n,avail,left=Ints('cursor size avail left')
    b.check('zlib_chunk_narrowing',And(between(i,0,n-1),n<=MAX),lambda m:
        between(i+If(n-i<cin,n-i,cin+int(m)),i+1,If(i+2**32-1<n,i+2**32-1,n)),'widen native count by one')
    b=Body('compress/zlib/deflate','deflate',106).need('nextOut.pointer + outOffset','UInt32(outLen)','inout nextAvailOut','return outLen - Int64(nextAvailOut)')
    room=If(n-i>cout,cout,n-i)
    b.check('deflate_output_frontier',And(i>=0,i<n,n<=MAX,between(left,0,room)),lambda m:
        And(between(i+room-left,i,n),i+room-(0 if m else left)+left<=n),'count unused output as written')
    b=Body('compress/zlib/inflate','inflate',102).need('UInt32(availIn)','inout nextAvailIn','let remainingIn: Int64 = Int64(nextAvailIn)','let consumed = availIn - remainingIn','inBufOffset += consumed availIn = remainingIn lastConsumedIn = consumed')
    b.check('inflate_input_conservation',And(i>=0,between(avail,0,cin),i+avail<=n,n<=MAX,between(left,0,avail)),lambda m:
        And(between(i+avail-left,i,n),i+(avail if m else avail-left)+left==i+avail),'advance past unread suffix')

def actors():
    f='actors/semaphore'
    b=Body(f,'signal')
    delta,edge=b.nums('let n = cnt.fetchAdd(#) if (n == #)')
    b.need('synchronized(mtx) { cond.notifyAll()')
    n=BitVec('permits',64)
    b.check('actor_empty_to_nonempty',n!=bv(-1),lambda m:
        ((n+delta if m else n)==edge)==And(n==0,n+delta!=0),'test post-increment count')
    b=Body(f,'wait').need('if (n > 0) { cnt.fetchSub(1) return true','while (cnt.load() == 0)','timeElapsed >= timeout','return false','cond.wait(timeout: timeout - timeElapsed)','cnt.fetchSub(1) true')
    more=BitVec('intervening_signals',64)
    b.check('actor_single_consumer_credit',And(n!=0,ULE(more,~n)),lambda m:
        And(ULT(n+more-1,n+more),(n if m else n+more)-1==n-1+more),'store stale count over concurrent signals')
    elapsed,timeout=Ints('elapsed timeout')
    b.check('actor_wait_residual',And(elapsed>=0,timeout>=0),lambda m:
        Implies(elapsed<timeout+int(m),between(timeout-elapsed,1,timeout)),'wait at deadline')
    b=Body('actors/priority_queue','add').need('priority <= 0 || priority > numOfPriorities','throw IllegalArgumentException','queuePool[priority - 1].add(item)','semaphore.signal()')
    p,levels=Ints('priority levels')
    b.check('mailbox_priority_bijection',levels>0,lambda m:
        And(p>0,p<=levels)==between(p-int(not m),0,levels-1),'use one-based slot')
    b=Body('actors/priority_queue','remove').need('if (!semaphore.wait(timeout))','return None','var index: Int64 = -1','for (i in 0..numOfPriorities)','if (queuePool[i].size > 0) { index = i }','queuePool[index].remove()')
    queues=Bools(' '.join('q%d'%i for i in range(int(re.search('DEFAULT_NUM_OF_PRIORITIES = (\\d+)',source(b.short))[1]))))
    def highest(m):
        idx=IntVal(-1)
        for i,active in enumerate(queues):
            idx=If(And(active,Or(idx<0,Not(m))),i,idx)
        return And(Or(*[And(idx==i,q) for i,q in enumerate(queues)]),
            *[Implies(q,idx>=i) for i,q in enumerate(queues)])
    b.check('mailbox_highest_ready_snapshot',Or(queues),highest,'stop on first occupied queue')
