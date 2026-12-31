"""Gregorian arithmetic, AD1 and Unix seconds, normalized Duration operands."""
from core import *

T='time/date_time'
C=constants('time/constants')
day=C['SECS_PER_DAY']
ns=C['NS_PER_SEC']
epoch=C['SECS_OF_UNIX_TO_AD1']
lower=C['SECS_OF_MIN_TO_AD1']
upper=C['SECS_OF_MAX_TO_AD1']

def guard(body):
    return match(body.code,r'^if \((.*?)\) \{').group(1)

def calendar():
    y,m,d,h,mi,s,n,k=Ints('year month date hour minute second nanos delta')
    yr=between(y,C['MIN_YEAR'],C['MAX_YEAR'])
    leapbody=Body(T,'isLeapYear')
    formula=leapbody.code.removeprefix('return ')
    def leap(year,mut=False):
        return expr(formula.replace('400','200') if mut else formula,year=year)
    b=Body(T,'daysAD1ToYear')
    base,quad,cent,cycle=nums(b.need('years = year - 1'),r'days = (\d+) \* years days \+= years / (\d+) days -= years / (\d+) days \+= years / (\d+)')
    def ordinal(year,mut=False):
        z=year-1
        return base*z+z/quad-z/cent+z/(cycle+int(mut))
    leapbody.pair('time_leap','leap predicate agrees with Gregorian ordinal difference','use 200-year exception',
                  lambda mut:leap(y,mut)!=(ordinal(y+1)-ordinal(y)==366),yr)
    b.pair('time_cycle','400 years span 146097 days','increase leap restoration divisor',
           lambda mut:ordinal(y+400,mut)-ordinal(y,mut)!=146097,yr,y>0)
    b=Body(T,'daysSinceAD1')
    b.need('year == 0','return -DAYS_OF_LEAP_YEAR','if (year > 0) { return daysAD1ToYear(year)',
           '-(daysAD1ToYear(-year + 1) + DAYS_OF_LEAP_YEAR)')
    def since(year,mut=False):
        extra=C['DAYS_OF_LEAP_YEAR']-int(mut)
        return If(year==0,-extra,If(year>0,ordinal(year),-ordinal(-year+1)-extra))
    b.pair('time_signed_year','BC reflection equals floor-based proleptic ordinal','use common year at year zero',
           lambda mut:since(y,mut)!=ordinal(y),yr)
    before=table('time/constants','DAYS_BEFORE')
    months=table('time/constants','DAYS_OF_MONTH')
    b=Body(T,'daysIn')
    feb,length=nums(b.need('return DAYS_OF_MONTH[month]'),r'month == (\d+) && isLeapYear\(year\)\) \{ return (\d+)')
    def days(i,mut=False):
        return If(And(i==feb,leap(y)),length-int(mut),months[i])
    b.pair('time_month_length','each month agrees with adjacent cumulative boundaries','shorten leap February',
           lambda mut:Or(*[Or(days(i,mut)!=before[i]-before[i-1]+If(And(i==2,leap(y)),1,0),
                               days(i,mut)<28,days(i,mut)>31) for i in range(1,13)]),yr)
    b.pair('time_month_guard','month guard exactly protects table domain','reject December',
           lambda mut:expr(guard(b).replace('> 12','>= 12') if mut else guard(b),month=m)==between(m,1,12))
    b=Body(T,'toSecondInYear')
    threshold,inc=nums(b.need('DAYS_BEFORE[month - 1] + dayOfMonth - 1','days * SECS_PER_DAY',
                             'hour * SECS_PER_HOUR','minute * SECS_PER_MINUTE','secInYear += second'),
                       r'month > (\d+) && isLeapYear\(year\)\) \{ days \+= (\d+)')
    tod=h*C['SECS_PER_HOUR']+mi*C['SECS_PER_MINUTE']+s
    clock_domain=(between(h,0,23),between(mi,0,59),between(s,0,59))
    def second(i,mut=False):
        return (before[i-1]+d-1+If(And(i>threshold,leap(y)),inc-int(mut),0))*day+tod
    def year_bad(mut):
        return Or(*[And(d<=days(i),Or(second(i,mut)<0,second(i,mut)>=(ordinal(y+1)-ordinal(y))*day,
                      second(i,mut)/day!=Sum([days(j) for j in range(1,i)])+d-1)) for i in range(1,13)])
    b.pair('time_second_in_year','ordinal and second bounds for every month','drop leap day correction',year_bad,yr,d>=1,*clock_domain)
    for name,value in [('hour',h),('minute',mi),('second',s),('dayOfYear',d+1)]:
        b=Body(T,'DateTime.'+name)
        rhs=b.code.split('return ')[1].split(' }')[0].replace('Int64(second)','second')
        b.pair('time_'+name,'field recovered from encoded day and time','advance input by one unit',
               lambda mut:expr(rhs,second=d*day+tod+int(mut)*{'hour':3600,'minute':60,'second':1,'dayOfYear':day}[name],**C)!=value,
               between(d,0,365),*clock_domain)
    b=Body(T,'dayOfYearToDate')
    b.need('if (dayOfYear > max)','0..MONTHS_PER_YEAR','DAYS_BEFORE[i + 1]','isLeapYear(year) && i >= 1',
           'if (i > 1) { daysBefore += 1','if (days >= daysOfYear)','monthAfter = i + 1','dayAfter = daysOfYear - daysBefore')
    def decode_bad(mut):
        month=date=IntVal(0)
        for i in reversed(range(C['MONTHS_PER_YEAR'])):
            end=before[i+1]+If(And(leap(y),i>=1),1,0)
            start=before[i]+If(And(leap(y),i>1),1,0)
            hit=end>d if mut else end>=d
            month,date=If(hit,i+1,month),If(hit,d-start,date)
        return Or(month<1,month>12,*[And(month==i,Or(date<1,date>days(i),
                      date+before[i-1]+If(And(i>2,leap(y)),1,0)!=d)) for i in range(1,13)])
    b.pair('time_ordinal_inverse','first matching cumulative end inverts day of year','skip last day of each month',
           decode_bad,yr,between(d,1,If(leap(y),366,365)))
    b=Body(T,'DateTime.addMonths')
    b.need('month + n','monthsAfter / MONTHS_PER_YEAR','monthsAfter % MONTHS_PER_YEAR',
           'if (monthAfter < 1) { yearAfter -= 1 monthAfter += MONTHS_PER_YEAR')
    total=m+k
    q=If(total<0,-((-total)/C['MONTHS_PER_YEAR']),total/C['MONTHS_PER_YEAR'])
    rem=total-q*C['MONTHS_PER_YEAR']
    def month_bad(mut):
        repair=rem<(0 if mut else 1)
        out=If(repair,rem+12,rem)
        return Or(out<1,out>12,(y+q-If(repair,1,0))*12+out!=y*12+m+k)
    b.pair('time_month_shift','negative and positive month shifts conserve calendar index','leave zero remainder uncorrected',
           month_bad,between(m,1,12),between(k,MIN,MAX),between(total,MIN,MAX),yr)
    b=Body(T,'DateTime.ofEpoch')
    b.need('nanosecond < 0 || nanosecond > MAX_NANOSECOND','second < SECS_OF_MIN_TO_AD1 - SECS_OF_UNIX_TO_AD1',
           'second > SECS_OF_MAX_TO_AD1 - SECS_OF_UNIX_TO_AD1','seconds = second + SECS_OF_UNIX_TO_AD1','checkResultYear(seconds)')
    Body(T,'checkResultYear').need('seconds >= SECS_OF_MAX_TO_AD1 || seconds < SECS_OF_MIN_TO_AD1')
    def epoch_bad(mut):
        early=Or(n<0,n>C['MAX_NANOSECOND'],s<lower-epoch,s>upper-epoch)
        ok=And(Not(early),True if mut else And(s+epoch>=lower,s+epoch<upper))
        return ok!=And(between(n,0,999999999),s>=lower-62135596800,s<upper-62135596800)
    b.pair('time_epoch_guard','combined guards enforce half-open epoch interval','omit final year check',epoch_bad,between(s,MIN,MAX))
    b=Body(T,'toEpochSeconds')
    b.need('daysSinceUnix(year)','days * SECS_PER_DAY','return secs + Int64(sec)')
    Body(T,'daysSinceUnix').need('daysSinceAD1(year)','return days - DAYS_OF_UNIX_TO_AD1')
    Body(T,'toSecondsFromAD1').need('toEpochSeconds(year, UInt32(secInYear)) + SECS_OF_UNIX_TO_AD1')
    def epoch_seconds(year,t,mut=False):
        return (ordinal(year)-C['DAYS_OF_UNIX_TO_AD1']+int(mut))*day+t
    b.pair('time_unix_encode','signed calendar seconds translate to AD1 without loss','shift Unix day origin',
           lambda mut:epoch_seconds(y,s,mut)+epoch!=since(y)*86400+s,yr,between(s,0,366*86400-1))
    b=Body(T,'toYearAndSecond')
    b.need('seconds -= SECS_OF_MIN_TO_AD1 year = MIN_YEAR','days = seconds / SECS_PER_DAY',
           'restSec = seconds % SECS_PER_DAY','days %= DAYS_PER_400YEARS','days -= DAYS_PER_100YEARS * times',
           'days %= DAYS_PER_4YEARS','days -= DAYS_OF_NORMAL_YEAR * times','restSec + days * SECS_PER_DAY')
    divisors=[C[key] for key in re.findall(r'times = days / (\w+)',b.code)]
    spans=[int(v) for v in re.findall(r'year \+= (\d+) \* times',b.code)]+[1]
    shifts=[int(v) for v in re.findall(r'times -= times >> (\d+)',b.code)]
    # Cut at the first %= operation. The remaining state repeats every
    # 400 years, including the epoch shift used for negative input seconds.
    period=divisors[0]*day
    adjusted=If(s<0,s-lower,s)
    initial=If(s<0,C['MIN_YEAR'],C['START_AD_YEAR'])
    def cycle_bad(mut):
        chunk=adjusted/day/divisors[0]
        start=initial+(spans[0]+int(mut))*chunk
        offset=(adjusted/day%divisors[0])*day+adjusted%day
        return Or((start-1)%400!=0,start<C['MIN_YEAR'],start>C['MAX_YEAR'],
                  ((start-1)/400)*period+offset!=s)
    b.pair('time_epoch_cycle','negative and positive inputs split into aligned Gregorian cycles','increment cycle stride',
           cycle_bad,s>=lower,s<upper)
    # Represent the three div operations by exact Euclidean quotient
    # constraints. These uniquely determine all intermediates, even at
    # the exceptional last days of a century or four-year group.
    c,q,r=Ints('hundreds fours years')
    def inverse_bad(mut):
        remaining=d
        year=IntVal(1)
        equations=[]
        for i,quot in enumerate((c,q,r),1):
            unit=divisors[i]
            equations.append(between(remaining-quot*unit,0,unit-1))
            step=quot
            if i in (1,3):
                step=quot-quot/(1<<(shifts[i//2]+int(mut and i==3)))
            year=year+spans[i]*step
            remaining=remaining-step*unit
        rest=s+remaining*day
        error=Or(year<1,year>400,rest<0,rest>=If(leap(year),366,365)*day,
                 epoch_seconds(year,rest)+epoch!=d*day+s)
        return And(*equations,error)
    b.pair('time_epoch_roundtrip','every cycle day and second decodes into a valid year and re-encodes','miss last leap-day correction',
           inverse_bad,between(d,0,divisors[0]-1),between(s,0,day-1))
    duration()

def duration():
    a,b,u,v=Ints('left right ns_left ns_right')
    for key,lo,hi in [('isSumOverflow',MIN,MAX),('checkSecAdd',C['MIN_UTC_SECS'],C['MAX_UTC_SECS'])]:
        body=Body(T,key)
        code=body.code[7:] if key=='isSumOverflow' else guard(body)
        code=code.replace('Int64.Min','MIN_INT64').replace('Int64.Max','MAX_INT64')
        body.pair('time_'+key,'directional guards exactly test raw seconds range','reject upper endpoint',
                  lambda mut:expr(code.replace('left > ','left >= ') if mut else code,left=a,right=b,**C)==between(a+b,lo,hi),
                  between(a,lo,hi),between(b,MIN,MAX))
    body=Body(T,'checkMul')
    body.need('right > Int64.Max / left','right < Int64.Min / left')
    for key in ['Weeks','Days','Hours','Minutes']:
        caller=Body(T,'DateTime.add'+key)
        factor=C[match(caller.code,r'checkMul\((\w+), n\)').group(1)]
        caller.pair('time_add'+key+'_product','positive scale guard iff Int64 product fits','reject exact quotient',
                    lambda mut:between(b,-((-MIN)//factor),MAX//factor-int(mut))!=between(b*factor,MIN,MAX),between(b,MIN,MAX))
    for line,op in [(826,1),(848,-1)]:
        body=Body(T,line)
        plus=op==1
        sym='+' if plus else '-'
        body.need(f'var sec = d.sec {sym} r.sec',f'var ns = Int64(d.ns) {sym} Int64(r.ns)',
                  'if (ns >= NS_PER_SEC)' if plus else 'if (ns < 0)',f'sec {sym}= 1',
                  'ns -= NS_PER_SEC' if plus else 'ns += NS_PER_SEC','UInt32(ns)')
        raw=u+op*v
        def bad(mut):
            adjust=raw>=ns+int(mut) if plus else raw<int(mut)
            r=raw-If(adjust,op*ns,0)
            t=a+op*b+If(adjust,op,0)
            return Or(r<0,r>=10**9,t<MIN,t>MAX,t*10**9+r!=(a*10**9+u)+op*(b*10**9+v))
        body.pair('time_duration_'+('add' if plus else 'sub'),'canonical nanoseconds and exact total after raw guard',
                  'shift carry or borrow boundary',bad,between(u,0,ns-1),between(v,0,ns-1),between(a,lower,upper-1),
                  between(b,MIN+int(not plus),MAX),between(a+op*b,C['MIN_UTC_SECS'],C['MAX_UTC_SECS']))
