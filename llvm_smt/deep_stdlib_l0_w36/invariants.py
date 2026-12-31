"""Hand-crafted deep invariants over live stdlib expressions.

Each row takes one expression G from the source. G is evaluated with Cangjie's checked arithmetic, so any overflow
under the precondition is itself a counterexample. The property is evaluated in unbounded (72 or 136 bit) arithmetic.
row = (file, line, guard, variables, precondition, property, mutant old, mutant new, summary, aliases)
"""
import re
from cparse import TYPES, Drift, Parser
from engine import Exec, State, V, ext, truth
import z3

ROWS = []


def I(file, line, guard, vars_, pre, prop, old, new, summary, alias=None):
    ROWS.append((file, line, guard, vars_, pre, prop, old, new, summary, alias or {}))


L, D, S, W, T, C, E_ = "collection/array_list.cj", "collection/array_deque.cj", "collection/array_stack.cj", "sync/reentrant_read_write_mutex.cj", "time/date_time.cj", "core/char_extension.cj", "core/string_common.cj"
RING = "0 <= _head && _head < _data.size && 0 <= _tail && _tail < _data.size"
RV = "_head,_tail,_data.size:Int64"
I(D, 46, "_head > _tail", RV, RING, "(if (G) { _data.size - _head + _tail } else { _tail - _head }) >= 0 && (if (G) { _data.size - _head + _tail } else { _tail - _head }) < _data.size", ">", "<", "ring size stays in [0, capacity)")
I(D, 68, "_data.size - 1", RV, RING + " && _tail == 0", "0 <= G && G < _data.size", "- 1", "- 0", "wrapped last index in bounds")
I(D, 70, "_tail - 1", RV, RING + " && _tail != 0", "0 <= G && G < _data.size", "- 1", "- 2", "last index in bounds")
I(D, 126, "_head == _data.size - 1", RV, RING, "(if (G) { 0 } else { _head + 1 }) < _data.size", "- 1", "- 2", "advanced head in bounds")
I(D, 142, "_tail == 0", RV, RING, "(if (G) { _data.size - 1 } else { _tail - 1 }) >= 0", "== 0", "== 1", "retreated tail in bounds")
I(D, 157, "oldCapacity + (oldCapacity >> 1)", "oldCapacity:Int64", "0 <= oldCapacity && oldCapacity <= 4611686018427387904", "G >= oldCapacity", ">> 1", "<< 1", "growth is monotone without overflow")
I(D, 222, "_data.size - size - 1", "_data.size,size:Int64", "0 <= size && size < _data.size", "G >= 0 && size + G < _data.size", " - 1", "", "one ring slot always kept free")
I(L, 22, "index >= size || index < 0", "index,size:Int64", "size >= 0", "!G ==> 0 <= index && index < size", ">=", ">", "accepted index in bounds")
I(L, 30, "index > size || index < 0", "index,size:Int64", "size >= 0", "!G ==> 0 <= index && index <= size", " || index < 0", "", "accepted insert position in bounds")
I(L, 486, "UInt64(index) >= UInt64(mySize)", "index,mySize:Int64", "mySize >= 0", "G == (index < 0 || index >= mySize)", ">=", ">", "unsigned trick equals the signed check")
I(L, 595, "mySize + cSize > myData.size", "mySize,cSize,myData.size:Int64", "0 <= mySize && mySize <= myData.size && 0 <= cSize && cSize <= 4611686018427387904 && myData.size < 4611686018427387904", "!G ==> mySize + cSize <= myData.size", "+", "-", "bulk insert fits")
RNG = "start < 0 || end < 0 || end > mySize || (closed && end == mySize)"
I(L, 836, RNG, "start,end,mySize:Int64;closed:Bool", "mySize >= 0", "!G ==> 0 <= start && 0 <= end && end <= mySize && (closed ==> end < mySize)", "end == mySize", "end == 0", "slice end in bounds, closed range included")
I(L, 871, RNG, "start,end,mySize:Int64;closed:Bool", "mySize >= 0", "!G ==> 0 <= start && 0 <= end && end <= mySize", "start < 0 || ", "", "slice start non-negative")
I(L, 930, "j & 63", "j:Int64", "j >= 0", "0 <= G && G < 64 && (j >> 6) * 64 + G == j", "63", "64", "bit offset within the word")
I(L, 930, "j >> 6", "j,n:Int64", "0 <= j && j < n && n <= 4611686018427387904", "0 <= G && G * 64 <= j && j < G * 64 + 64", "6", "5", "word index covers the bit")
I(L, 1124, "mySize - count <= 0", "mySize,count:Int64", "mySize >= 0 && count >= 0", "!G ==> count < mySize", " - count", "", "removed count below size")
I(L, 1612, "myData.size - mySize >= additional", "myData.size,mySize,additional:Int64", "0 <= mySize && mySize <= myData.size", "G ==> mySize + additional <= myData.size", " - mySize", "", "capacity test without overflow")
I(L, 1615, "additional > Int64.Max - mySize", "mySize,additional:Int64", "mySize >= 0", "!G ==> mySize + additional <= 9223372036854775807", " - mySize", "", "requested capacity representable")
I(L, 1994, "UInt64(index) > UInt64(mySize)", "index,mySize:Int64", "mySize >= 0", "G == (index < 0 || index > mySize)", ">", ">=", "unsigned insert check equals the signed one")
I(L, 2008, "index > mySize || index < 0", "index,mySize:Int64", "mySize >= 0", "!G ==> 0 <= index && index <= mySize", " || index < 0", "", "insert position in bounds")
GROW = "oldCapacity > Int64.Max - (oldCapacity >> 1)"
I(L, 2023, GROW, "oldCapacity:Int64", "oldCapacity >= 0", "!G ==> oldCapacity + (oldCapacity >> 1) <= 9223372036854775807", ">> 1", ">> 2", "growth saturates before overflow")
I(L, 3109, "(span >> 1) + start", "span,start:Int64", "0 <= start && 0 < span && span <= 9223372036854775807 - start", "start <= G && G < start + span", ">> 1", ">> 0", "midpoint inside the span")
I(L, 3567, "leftBound + ((rightBound - leftBound) >> 1)", "leftBound,rightBound:Int64", "0 <= leftBound && leftBound < rightBound", "leftBound <= G && G < rightBound", ">> 1", ">> 0", "midpoint without overflow")
H = "collection/hash_map.cj"
I(H, 49, "(UInt64(h) >> 1) & 0x7Fu64", "h:Int64", "true", "G <= 127", "0x7Fu64", "0xFFu64", "tag never collides with control bytes")
I(H, 87, "(required + ((required + 2) / 3)) - 1", "required:Int64", "6 < required && required < 1073741824", "(G + 1) * 3 >= required * 4 && (G + 1) * 3 < required * 4 + 3", "+ 2", "+ 0", "least capacity meeting the 3/4 load factor")
I("collection/linked_list.cj", 628, "index < 0 || index >= _size", "index,_size:Int64", "_size >= 0", "!G ==> 0 <= index && index < _size", ">=", ">", "node index in bounds")
I("collection/tree_map.cj", 1569, "begin + ((end - begin) >> 1)", "begin,end:Int64", "0 <= begin && begin < end", "begin <= G && G < end", ">> 1", ">> 0", "build midpoint inside the range")
I(S, 133, "_data.size - _size >= additional", "_data.size,_size,additional:Int64", "0 <= _size && _size <= _data.size", "G ==> _size + additional <= _data.size", " - _size", "", "stack capacity test")
I(S, 174, "oldCapacity + (oldCapacity >> 1)", "oldCapacity:Int64", "0 <= oldCapacity && oldCapacity <= 4611686018427387904", "G >= oldCapacity", ">> 1", "<< 1", "stack growth without overflow")

I(W, 154, "Int64(state & 0xFFFFFFFF)", "state:UInt64", "true", "0 <= G && G <= 4294967295 && ((state - G) & 0xFFFFFFFF) == 0", "0xFFFFFFFF", "0x7FFFFFFF", "write count is the exact low half")
I(W, 158, "Int64(state >> 32)", "state:UInt64", "true", "0 <= G && G * 4294967296 <= state && state < (G + 1) * 4294967296", "32", "33", "share count is the exact high half")
SH, WR = {"decodeShareCount(currState)": "shares"}, {"decodeWriteCount(currState)": "writes"}
RW = "0 <= shares && shares <= 4294967295 && 0 <= writes && writes <= 4294967295"
I(W, 167, "writeCount < 0 || writeCount > MAX_WRITE_COUNT - currWriteCount", "writeCount,currWriteCount:Int64", "0 <= currWriteCount && currWriteCount <= 4294967295", "!G ==> writeCount >= 0 && currWriteCount + writeCount <= 4294967295", " - currWriteCount", "", "recursive write count never carries into readers")
I(W, 184, "decodeShareCount(currState) >= MAX_SHARE_COUNT", "shares:Int64", "0 <= shares && shares <= 4294967295", "!G ==> shares + 1 <= 4294967295", ">=", ">", "reader increment cannot wrap", SH)
I(W, 187, "currState + SHARE_UNIT", "currState:UInt64", "(currState >> 32) < 4294967295", "(G >> 32) == (currState >> 32) + 1 && (G & 0xFFFFFFFF) == (currState & 0xFFFFFFFF)", "SHARE_UNIT", "WRITE_UNIT", "adds one reader, keeps the write half")
I(W, 232, "decodeWriteCount(currState) < 1", "writes:Int64", "0 <= writes", "!G ==> writes - 1 >= 0", "1", "0", "write unlock needs a held write lock", WR)
I(W, 244, "decodeShareCount(currState) <= 0 || decodeWriteCount(currState) != 0", "shares,writes:Int64", RW, "!G ==> shares >= 1 && writes == 0", " || writes != 0", "", "lock order: no writer while the last readers leave", SH | WR)
I(W, 330, "decodeShareCount(currState) <= 0 || decodeWriteCount(currState) <= 0", "shares,writes:Int64", RW, "!G ==> shares >= 1 && writes >= 1", "<= 0 ||", "< 0 ||", "downgrade release needs both holds", SH | WR)
Q = "sync/semaphore.cj"
I(Q, 49, "amount < 0 || amount > initValue", "amount,initValue:Int64", "initValue >= 0", "!G ==> 0 <= amount && amount <= initValue", " || amount > initValue", "", "acquire amount can be satisfied")
I(Q, 76, "countValue.load() < amount", "permits,amount:Int64", "0 <= amount && 0 <= permits", "!G ==> permits - amount >= 0", "<", "< 0 -", "tryAcquire never drives permits negative", {"countValue.load()": "permits"})
I(Q, 99, "amount > initValue - oldValue", "amount,initValue,oldValue:Int64", "0 <= oldValue && oldValue <= initValue && 0 <= amount", "!G ==> oldValue + amount <= initValue", " - oldValue", "", "release never exceeds the initial permits")
I("sync/sync_counter.cj", 45, "cur <= 0", "cur:Int64", "true", "!G ==> cur - 1 >= 0", "<=", "<", "countdown stops at zero")

YS = "second < 31622400"
I(T, 131, "Int64(second) / SECS_PER_DAY + 1", "second:UInt32", YS, "1 <= G && G <= 366", "+ 1", "+ 2", "day of year in 1..366")
I(T, 142, "Int64(second) % SECS_PER_DAY / SECS_PER_HOUR", "second:UInt32", YS, "0 <= G && G <= 23", "% SECS_PER_DAY ", "", "hour in 0..23")
I(T, 153, "Int64(second) % SECS_PER_HOUR / SECS_PER_MINUTE", "second:UInt32", YS, "0 <= G && G <= 59", "% SECS_PER_HOUR ", "", "minute in 0..59")
I(T, 164, "Int64(second) % SECS_PER_MINUTE", "second:UInt32", YS, "0 <= G && G <= 59", "%", "/", "second in 0..59")
I(T, 297, "nanosecond < 0 || nanosecond > MAX_NANOSECOND", "nanosecond:Int64", "true", "!G ==> 0 <= nanosecond && nanosecond <= 999999999", "nanosecond < 0 || ", "", "nanosecond in range")
LEAP, YR = "year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)", "0 - 999999999 <= year && year <= 999999999"
I(T, 1361, LEAP, "year:Int64", YR, "G == (year % 400 == 0 || (year % 4 == 0 && year % 100 != 0))", "% 400", "% 200", "Gregorian leap rule, proleptic years included")
I(T, 1314, "365 * years", "years:Int64", "0 - 1000000000 <= years && years <= 1000000000", "G == years * 365", "365", "366", "base days without overflow")
I(T, 1315, "years / 4", "years:Int64", "0 <= years && years <= 1000000000", "G * 4 <= years && years < G * 4 + 4", "4", "5", "leap days counted by floor")
I(T, 1334, "Int64(second) - offset", "second:UInt32;offset:Int64", YS + " && 0 - 89999 <= offset && offset <= 93599", "G + offset == second && G < 31622400 + 90000", "-", "+", "UTC shift is exact, moves at most one year")
I(T, 1375, "month < 1 || month > 12", "month:Int64", "true", "!G ==> 1 <= month && month <= 12", "< 1", "< 0", "month in 1..12")
I(T, 1541, "DAYS_BEFORE[month - 1] + dayOfMonth - 1", "month,dayOfMonth:Int64", "1 <= month && month <= 12 && 1 <= dayOfMonth && dayOfMonth <= DAYS_BEFORE[month] - DAYS_BEFORE[month - 1]", "0 <= G && G <= 364 && G < DAYS_BEFORE[month]", "month - 1", "month", "day index lies inside its month")
I(T, 1545, "days * SECS_PER_DAY", "days:Int64", "0 <= days && days <= 365", "0 <= G && G + 86399 <= 4294967295", "SECS_PER_DAY", "SECS_PER_DAY * SECS_PER_DAY", "year seconds fit UInt32")
N = "time/i_enums.cj"
DOW, MON = {"this.toInteger()": "dow"}, {"this.toInteger()": "mon"}
I(N, 107, "(this.toInteger() + n % DAYS_PER_WEEK + DAYS_PER_WEEK) % DAYS_PER_WEEK", "dow,n:Int64", "0 <= dow && dow <= 6", "0 <= G && G <= 6", " + DAYS_PER_WEEK)", ")", "weekday stays 0..6 for every n", DOW)
I(N, 111, "(this.toInteger() - n % DAYS_PER_WEEK + DAYS_PER_WEEK) % DAYS_PER_WEEK", "dow,n:Int64", "0 <= dow && dow <= 6", "0 <= G && G <= 6", " + DAYS_PER_WEEK)", ")", "weekday stays 0..6 for every n", DOW)
I(N, 200, "(this.toInteger() - 1 + n % MONTHS_PER_YEAR + MONTHS_PER_YEAR) % MONTHS_PER_YEAR + 1", "mon,n:Int64", "1 <= mon && mon <= 12", "1 <= G && G <= 12", " + MONTHS_PER_YEAR)", ")", "month stays 1..12 for every n", MON)
I(N, 211, "(this.toInteger() - 1 - n % MONTHS_PER_YEAR + MONTHS_PER_YEAR) % MONTHS_PER_YEAR + 1", "mon,n:Int64", "1 <= mon && mon <= 12", "1 <= G && G <= 12", " + MONTHS_PER_YEAR)", ")", "month stays 1..12 for every n", MON)
Z = "time/timezone.cj"
I(Z, 61, "jday < 1 || jday > 365", "jday:Int64", "true", "!G ==> 1 <= jday && jday <= 365", "< 1", "< 0", "POSIX Jn DST rule day in 1..365")
I(Z, 72, "mon < 1 || mon > 12", "mon:Int64", "true", "!G ==> 1 <= mon && mon <= 12", "> 12", "> 13", "POSIX DST rule month in 1..12")
I(Z, 77, "week < 1 || week > 5", "week:Int64", "true", "!G ==> 1 <= week && week <= 5", "> 5", "> 6", "POSIX DST rule week in 1..5")
I(Z, 92, "day < 0 || day > 365", "day:Int64", "true", "!G ==> 0 <= day && day <= 365", "day < 0 || ", "", "POSIX n DST rule day in 0..365")
I(Z, 196, "second < MIN_OFFSET || second > MAX_OFFSET", "second:Int64", "true", "!G ==> 0 - 90000 < second && second < 93600", " || second > MAX_OFFSET", "", "UTC offset within the TZif limits")
I(Z, 251, "id.contains(\"..\") || id.contains(\"\\0\") || id.contains(\"\\\\\") || id[0] == b'/' || id[0] == b'\\\\'", "dots,nul,bs:Bool;id0:UInt8", "true", "!G ==> !dots && !nul && !bs && id0 != 47", "dots || ", "", "no path traversal out of the tz directory",
  {'id.contains("..")': "dots", 'id.contains("\\0")': "nul", 'id.contains("\\\\")': "bs", "id[0]": "id0"})

I(C, 86, "(this >= r'\\u{0009}' && this <= r'\\u{000D}') || this == r'\\u{0020}'", "this:Rune", "true", "G == ((this >= 9 && this <= 13) || this == 32)", "0009", "000A", "ASCII whitespace set")
I(C, 92, "UInt32(this) - UInt32(ASCII_UPPER_TO_LOWER_DIFF)", "this:Rune", "97 <= this && this <= 122", "65 <= G && G <= 90", " - ", " + ", "upper-casing stays in A..Z")
I(C, 101, "UInt32(this) + UInt32(ASCII_UPPER_TO_LOWER_DIFF)", "this:Rune", "65 <= this && this <= 90", "97 <= G && G <= 122", " + ", " - ", "lower-casing stays in a..z")
I(C, 112, "index < 0 || index >= arr.size", "index,arr.size:Int64", "arr.size >= 0", "!G ==> 0 <= index && index < arr.size", ">=", ">", "decoder start in bounds")
I(C, 126, "byte >= HIGH_5_UInt8", "byte:UInt8", "true", "!G ==> byte < 248", "HIGH_5_UInt8", "255", "no 5-byte lead accepted")
I(C, 138, "byte < HIGH_1_UInt8", "byte:UInt8", "true", "G == (byte < 128)", "HIGH_1", "HIGH_2", "one-byte class is ASCII")
I(C, 139, "byte < HIGH_3_UInt8", "byte:UInt8", "byte >= 192", "G == (byte < 224)", "HIGH_3", "HIGH_4", "two-byte lead class")
I(C, 140, "byte < HIGH_4_UInt8", "byte:UInt8", "byte >= 224", "G == (byte < 240)", "HIGH_4", "HIGH_5", "three-byte lead class")
I(C, 149, "ch <= UTF8_1_MAX", "ch:UInt32", "true", "G == (ch < 0x80)", "UTF8_1", "UTF8_2", "1-byte size boundary")
I(C, 150, "ch <= UTF8_2_MAX", "ch:UInt32", "true", "G == (ch < 0x800)", "UTF8_2", "UTF8_3", "2-byte size boundary")
I(C, 151, "ch <= UTF8_3_MAX", "ch:UInt32", "true", "G == (ch < 0x10000)", "UTF8_3", "UTF8_2", "3-byte size boundary")
I(C, 152, "ch <= UTF8_4_MAX", "ch:UInt32", "true", "G == (ch < 0x110000)", "<=", "<", "last scalar value accepted")
I(C, 245, "UInt8(((ch >> SHIFT_6) & LOW_5_MASK) | HIGH_2_MASK)", "ch:UInt32", "0x80 <= ch && ch <= 0x7FF", "0xC2 <= G && G <= 0xDF && (G & 31) == (ch >> 6)", "SHIFT_6", "SHIFT_12", "2-byte lead never overlong")
I(C, 246, "UInt8(((ch) & LOW_6_MASK) | HIGH_1_MASK)", "ch:UInt32", "0x80 <= ch && ch <= 0x7FF", "0x80 <= G && G <= 0xBF && (G & 63) == (ch & 63)", "LOW_6", "LOW_5", "continuation byte keeps six bits")
I(C, 249, "UInt8(((ch >> SHIFT_12) & LOW_4_MASK) | HIGH_3_MASK)", "ch:UInt32", "0x800 <= ch && ch <= 0xFFFF", "0xE0 <= G && G <= 0xEF && (G & 15) == (ch >> 12)", "SHIFT_12", "SHIFT_6", "3-byte lead exact")
I(C, 254, "UInt8(((ch >> SHIFT_18) & LOW_3_MASK) | HIGH_4_MASK)", "ch:UInt32", "0x10000 <= ch && ch <= 0x10FFFF", "0xF0 <= G && G <= 0xF4", "SHIFT_18", "SHIFT_12", "4-byte lead at most F4")
I(C, 312, "index > arrSize || lengthOfCharBytes > arrSize - index", "index,arrSize,lengthOfCharBytes:Int64", "0 <= index && 0 <= arrSize && 1 <= lengthOfCharBytes", "!G ==> index + lengthOfCharBytes <= arrSize", "arrSize - index", "arrSize", "encoded rune fits the buffer")
I(E_, 65, "(byte1 & 0x1e) == 0 || (byte2 & 0xc0) != 0x80", "byte1,byte2:UInt8", "0xC0 <= byte1 && byte1 <= 0xDF", "!G ==> ((byte1 & 31) << 6) + (byte2 & 63) >= 0x80 && 0x80 <= byte2 && byte2 <= 0xBF", "0x1e", "0x1f", "2-byte overlong forms rejected")
CONT = "0x80 <= byte2 && byte2 <= 0xBF"
I(E_, 116, "(byte1 & 0b1111) == 0 && (byte2 & 0b00100000) == 0", "byte1,byte2:UInt8", "0xE0 <= byte1 && byte1 <= 0xEF && " + CONT, "!G ==> ((byte1 & 15) << 12) + ((byte2 & 63) << 6) >= 0x800", "0b00100000", "0b00110000", "3-byte overlong forms rejected")
I(E_, 120, "(byte1 & 0b1111) == 0b1101 && (byte2 & 0b00100000) != 0", "byte1,byte2:UInt8", "0xE0 <= byte1 && byte1 <= 0xEF && " + CONT, "!G ==> ((byte1 & 15) << 12) + ((byte2 & 63) << 6) + 63 < 0xD800 || ((byte1 & 15) << 12) + ((byte2 & 63) << 6) > 0xDFFF", "0b1101", "0b1100", "surrogates rejected")
I(E_, 200, "(byte1 & 0b111) > 0b100", "byte1:UInt8", "0xF0 <= byte1 && byte1 <= 0xF7", "!G ==> byte1 <= 0xF4", "0b100", "0b101", "lead above F4 rejected")
I(E_, 205, "(byte1 & 0b111) == 0 && (byte2 & 0b00110000) == 0", "byte1,byte2:UInt8", "0xF0 <= byte1 && byte1 <= 0xF4 && " + CONT, "!G ==> ((byte1 & 7) << 18) + ((byte2 & 63) << 12) >= 0x10000", "0b00110000", "0b00111000", "4-byte overlong forms rejected")
I(E_, 210, "(byte1 & 0b111) == 0b100 && (byte2 & 0b00110000) != 0", "byte1,byte2:UInt8", "0xF0 <= byte1 && byte1 <= 0xF4 && " + CONT, "!G ==> ((byte1 & 7) << 18) + ((byte2 & 63) << 12) + 4095 <= 0x10FFFF", "0b00110000", "0b00010000", "code points above 10FFFF rejected")
I("core/array.cj", 339, "start < 0 || len < 0 || start > this.len || len > this.len - start", "start,len,this.len:Int64", "this.len >= 0", "!G ==> 0 <= start && 0 <= len && start + len <= this.len", "this.len - start", "this.len", "slice in bounds without overflow")
I("core/array.cj", 370, "UInt64(index) >= UInt64(this.len)", "index,this.len:Int64", "this.len >= 0", "G == (index < 0 || index >= this.len)", ">=", ">", "get index check")
I("core/string.cj", 64, "data.size > Int64(UInt32.Max)", "data.size:Int64", "data.size >= 0", "!G ==> data.size <= 4294967295", "UInt32.Max", "Int64.Max", "string length fits its UInt32 field")
I("core/duration.cj", 590, "second > 0 && second > (Int64.Max - subUnit) / div", "second,subUnit,div:Int64", "div == 1000000000 && 0 <= subUnit && subUnit < div", "!G && second > 0 ==> second * div + subUnit <= 9223372036854775807", " - subUnit", "", "duration conversion never overflows")
B = "core/string_builder.cj"
I(B, 190, "this.data.size - this.endIndex >= minCapacity", "this.data.size,this.endIndex,minCapacity:Int64", "0 <= this.endIndex && this.endIndex <= this.data.size", "G ==> this.endIndex + minCapacity <= this.data.size", " - this.endIndex", "", "append fits the buffer")
I(B, 193, "minCapacity > Int64.Max - this.endIndex", "minCapacity,this.endIndex:Int64", "0 <= this.endIndex", "!G ==> this.endIndex + minCapacity <= 9223372036854775807", " - this.endIndex", "", "required capacity representable")
I(B, 198, GROW, "oldCapacity:Int64", "oldCapacity >= 0", "!G ==> oldCapacity + (oldCapacity >> 1) <= 9223372036854775807", ">> 1", ">> 2", "builder growth saturates")
U = "unicode/unicode_extension.cj"
I(U, 3043, "(leftInterval + rightInterval) / 2", "leftInterval,rightInterval:Int64", "0 <= leftInterval && leftInterval <= rightInterval && rightInterval < 1048576", "leftInterval <= G && G <= rightInterval", "/ 2", "/ 1", "table search midpoint in bounds")
I(U, 3082, "Int64(codePosition) + Int64(offset)", "codePosition:UInt32;offset:Int32", "true", "G == codePosition + offset", "+", "-", "case mapping sum is exact")
I(U, 3083, "result < 0 || result > Int64(MAX_UNICODE_CODEPOINT)", "result:Int64", "true", "!G ==> 0 <= result && result <= 0x10FFFF", "result < 0 || ", "", "mapped code point is valid")
I("regex/matcher.cj", 123, "index < 0 || index >= input.size", "index,input.size:Int64", "input.size >= 0", "!G ==> 0 <= index && index < input.size", ">=", ">", "find start in bounds")
I("regex/match_data.cj", 90, "group < 0 || group >= pairCount", "group,pairCount:Int64", "pairCount >= 1", "!G ==> 0 <= group && 2 * group + 1 < 2 * pairCount", ">=", ">", "ovector pair in bounds")
I("regex/regex.cj", 49, "offset > input.size", "offset,input.size:Int64", "0 <= offset && 0 <= input.size", "!G ==> offset <= input.size", "input.size", "input.size + 1", "match offset in bounds")
X = "sort/unstable_sort.cj"
I(X, 120, "lo - b < e - hi", "lo,b,e,hi:Int64", "0 <= b && b <= lo && lo <= hi && hi <= e", "(if (G) { lo - b } else { e - hi }) <= (if (G) { e - hi } else { lo - b })", "<", ">", "recursion takes the smaller half, so depth is logarithmic")
I(X, 133, "(len >> 1) + begin", "len,begin:Int64", "2 <= len && 0 <= begin && len <= 9223372036854775807 - begin", "begin < G && G < begin + len", ">> 1", ">> 0", "pivot in range")
I(X, 135, "len >> 2", "len:Int64", "64 <= len", "1 <= G && (len >> 1) + 2 * G <= len && 2 * G <= (len >> 1)", ">> 2", ">> 1", "Tukey ninther samples in range")
M, MF = "math/math_funcs_cjnative.cj", "math/math_funcs.cj"
I(M, 88, "x == Int64.Min", "x:Int64", "true", "!G ==> 0 - x <= 9223372036854775807", "Int64.Min", "Int64.Max", "abs never overflows after the guard")
I(M, 754, "UInt64(exponent) & 1u64", "exponent:Int64", "true", "G <= 1 && ((exponent - G) & 1) == 0", "1u64", "3u64", "parity of negative exponents is right")
I(M, 774, "tmp >= (1u64 << 32)", "tmp:UInt64", "true", "(if (G) { tmp >> 32 } else { tmp }) < 4294967296", "32", "33", "mask search halves the exponent width")
I(MF, 758, "xx > UInt64(UInt32.Max)", "xx:UInt64", "true", "(if (G) { xx >> 32 } else { xx }) <= 4294967295", "UInt32.Max", "UInt64.Max", "leading-zero scan leaves 32 bits")
I(MF, 762, "xx > UInt64(UInt16.Max)", "xx:UInt64", "xx <= 4294967295", "(if (G) { xx >> 16 } else { xx }) <= 65535", "UInt16.Max", "UInt32.Max", "leading-zero scan leaves 16 bits")
I(MF, 1081, "Int64(x >> 8)", "x:UInt16", "true", "0 <= G && G <= 255", "8", "7", "population table index in bounds")
I(MF, 1221, "Int64(x & 0xFF)", "x:UInt16", "true", "0 <= G && G <= 255 && ((x - G) & 255) == 0", "0xFF", "0x1FF", "reversal table index in bounds")
I("fs/utils.cj", 102, "fileHandle > 0", "fileHandle:Int64", "true", "G ==> fileHandle >= 1", ">", ">=", "invalid handles rejected")
I("fs/utils.cj", 218, "b == b'/' || b == b'\\\\'", "b:UInt8", "true", "G == (b == 47 || b == 92)", " || b == b'\\\\'", "", "both Windows separators recognised")
I("fs/file.cj", 26, "count <= 0", "count:Int64", "true", "!G ==> count >= 1", "<=", "<", "native copy length positive")
I("fs/file.cj", 255, "length < 0", "length:Int64", "true", "!G ==> length >= 0", "< 0", "< 0 - 1", "truncate length non-negative")
I("fs/path.cj", 326, "path.size >= 2 && path[0].isAsciiLetter() && path[1] == b':'", "path.size:Int64;letter:Bool;p1:UInt8", "path.size >= 0", "G ==> 1 < path.size && p1 == 58", ">= 2", ">= 1", "drive prefix read only when present", {"path[0].isAsciiLetter()": "letter", "path[1]": "p1"})
I("io/byte_buffer.cj", 185, "count > myData.size - pos", "count,myData.size,pos:Int64", "0 <= count && 0 <= pos && pos <= myData.size", "!G ==> pos + count <= myData.size", " - pos", "", "write fits the buffer")
I("io/byte_buffer.cj", 219, "pos >= myData.size", "pos,myData.size:Int64", "0 <= pos && 0 <= myData.size", "!G ==> pos < myData.size", ">=", ">", "byte read in bounds")
I("io/buffered_input_stream.cj", 102, "len - len % inBuf.size", "len,inBuf.size:Int64", "0 <= len && len <= 1099511627776 && inBuf.size == 4096", "0 <= G && G <= len && G % 4096 == 0", "- len", "+ len", "direct read is whole buffers")
I("io/buffered_output_stream.cj", 81, "len < outBufSize && len <= outBufSize - curPos", "len,outBufSize,curPos:Int64", "0 <= len && 0 <= curPos && curPos <= outBufSize", "G ==> curPos + len <= outBufSize", " - curPos", "", "buffered write in bounds")
I("io/io_utils.cj", 65, "sum <= 0 || sum > MAX_DIRECT_ALLOC_SIZE", "sum:Int64", "true", "!G ==> 0 < sum && sum <= MAX_DIRECT_ALLOC_SIZE", "sum <= 0 || ", "", "wrapped length sums never allocated")
R = "reflect/enum_type_info_cjnative.cj"
I(R, 331, "lastDot < 0", "lastDot,name.size:Int64", "0 - 1 <= lastDot && lastDot < name.size", "!G ==> 0 <= lastDot && lastDot + 1 <= name.size", "< 0", "< 0 - 1", "constructor name suffix in bounds")
I(R, 508, "idx < params.size - 1", "idx,params.size:Int64", "0 <= idx && idx < params.size", "G ==> idx + 1 < params.size", " - 1", "", "separator only between parameters")
I("reflect/function_info_cjnative.cj", 60, "index < parameters.size - 1", "index,parameters.size:Int64", "0 <= index && index < parameters.size", "G ==> index + 1 < parameters.size", " - 1", "", "separator only between parameters")
I("reflect/utils.cj", 54, "parentheses < 0 || angleBrackets < 0", "parentheses,angleBrackets:Int64", "true", "!G ==> 0 <= parentheses && 0 <= angleBrackets", " || angleBrackets < 0", "", "bracket depth never negative")
I("reflect/utils.cj", 69, "parentheses != 0 || angleBrackets != 0", "parentheses,angleBrackets:Int64", "0 <= parentheses && 0 <= angleBrackets", "!G ==> parentheses + angleBrackets == 0", "parentheses != 0 || ", "", "brackets balanced at the end")
I("reflect/utils.cj", 83, "params.size != types.size", "params.size,types.size,i:Int64", "0 <= i && i < types.size && 0 <= params.size", "!G ==> i < params.size", "!=", ">", "pairwise type comparison in bounds")


def consts(std, file):
    """Numeric constants of the package, read from source. Later definitions may use earlier ones."""
    out = {}
    pkg = (std / file).parent
    text = [t for p in sorted(pkg.glob("*.cj")) for t in p.read_text(encoding="utf-8-sig").split("\n")]
    defs = {}
    for t in text:
        m = re.match(r"\s*(?:(?:public|private|internal|protected|static)\s+)*(?:const|let)\s+([A-Z][A-Za-z0-9_]*)\s*(?::\s*[\w<>]+)?\s*=\s*(.+?)\s*(?://.*|/\*.*)?$", t)
        if m:
            defs.setdefault(m[1], m[2])
    for _ in range(4):
        for k, v in defs.items():
            if k in out:
                continue
            e = re.sub(r"\b(0x[0-9a-fA-F_]+|0b[01_]+|\d[\d_]*)(?:[ui](?:8|16|32|64))?\b", r"\1", v)
            e = re.sub(r"\b(?:U?Int\d+|Rune)\(", "(", e)
            e = re.sub(r"[br]'(.)'", lambda m: str(ord(m[1])), e)
            if re.fullmatch(r"[\w\s+\-*/()<>|&\[\],]+", e):
                try:
                    r = eval(e.replace("/", "//"), {"__builtins__": {}}, dict(out))
                except Exception:
                    continue
                if isinstance(r, int) or isinstance(r, list) and all(isinstance(i, int) for i in r):
                    out[k] = r
    return out


def locate(std, row):
    lines = (std / row[0]).read_text(encoding="utf-8-sig").split("\n")
    hits = [i for i, l in enumerate(lines, 1) if row[2] in " ".join(l.split())]
    near = [i for i in hits if abs(i - row[1]) <= 12]
    if not near:
        raise Drift(f"guard {row[2]!r} not near line; hits {hits[:4]}; live text {' '.join(lines[row[1] - 1].split())!r}")
    return min(near, key=lambda i: abs(i - row[1]))


def model_id(std, row):
    k = [r for r in ROWS if r[0] == row[0]].index(row)
    return f"inv_{re.sub(r'[^A-Za-z0-9]+', '_', row[0][:-3])}_{locate(std, row)}_{k:02d}"


def task(row):
    from run import STD, check
    file, line, guard, vars_, pre, prop, old, new, summary, alias = row
    mid = model_id(STD, row)
    table = consts(STD, file)
    types = {}
    for part in vars_.split(";"):
        names, ty = part.split(":")
        types.update({n.strip(): TYPES[ty] for n in names.split(",")})
    for a, b in alias.items():
        guard = guard.replace(a, b)
    if old not in guard:
        raise Drift(f"mutation target {old!r} not in {guard!r}")

    def vc(text):
        x = Exec(table, cj=True, types=types, checked=True)
        p = Parser(text, True)
        p.depth = 1
        s, g = x.ev(p.expr(), State({}))[0]
        if p.v() != "":
            raise Drift(f"unparsed tail {p.v()!r} in {text!r}")
        if s.eff:
            raise Drift(f"unmodelled call {s.eff[0][0]} in {text!r}")
        width = 136 if "Duration" in summary or "duration" in summary else 72
        w = Exec(table, cj=True, types=types, wide=width)
        env = {"G": V(g.t if z3.is_bool(g.t) else ext(g, width), 1)}
        one = lambda t: truth(w.ev(Parser("(" + t + ")", True).expr(), State(env))[0][1])
        return z3.And(one(pre), z3.Not(z3.And(*s.ok, one(prop))))

    r, s = check(vc(guard))
    if r != "unsat":
        return mid, f"[FAIL] {mid}/fixed: z3 {r.upper()} {summary} {str(s.model())[:200] if r == 'sat' else ''}", None
    mutant = guard.replace(old, new, 1)
    r, _ = check(vc(mutant))
    if r != "sat":
        return mid, f"[FAIL] {mid}/neg: z3 {r.upper()} ({mutant})", None
    return mid, f"[PASS] {mid}/fixed: z3 UNSAT ({summary})", f"[PASS] {mid}/neg: z3 SAT ({mutant})", 1
