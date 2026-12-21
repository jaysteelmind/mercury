"""Pure exact-history proof contract. No live state, filesystem authority or I/O.

The independent builder uses sorted direct-map rows. Expected lookups come from
that map, not from the production traversal. All Perl children have isolated
HOME/TMPDIR and explicit JSON mode. Deliberately forged roots reach shape checks;
only a future canonical writer can make a fully audited root authoritative.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile

ROOT = Path(sys.argv[1]).resolve()
MODE = os.environ.get("PERL_JSON_PP_USE_B", "0")
BINDING = {"schema": 1, "project_id": "fixture-project", "domain": "launches",
           "collaboration_sha256": hashlib.sha256(b"isolated physical collaboration identity").hexdigest()}
cases = []
passed = failed = 0


def emit(name, ok, detail=""):
    global passed, failed
    if ok:
        passed += 1
        print("PASS " + name, flush=True)
    else:
        failed += 1
        print("FAIL " + name + " -- " + str(detail)[-1200:], flush=True)


def enc(x):
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()


def sha(x):
    return hashlib.sha256(x).hexdigest()


def wire(raw):
    return {"raw_hex": raw.hex()}


def groups(items):
    n = (len(items) + 31) // 32
    if n == 0:
        return [[]]
    q, r = divmod(len(items), n)
    result, at = [], 0
    for i in range(n):
        count = q + (i < r)
        result.append(items[at:at + count])
        at += count
    return result


def build(pairs):
    blobs = {}
    def save(raw):
        blobs[sha(raw)] = raw
        return sha(raw)
    def node(height, items):
        raw = enc({"binding": BINDING, "height": height, "items": items})
        assert len(raw) <= 16384
        leaf = height == 0
        return {"hash": save(raw), "height": height,
                "count": len(items) if leaf else sum(x["count"] for x in items),
                "first": (items[0]["key"] if leaf else items[0]["first"]) if items else None,
                "last": (items[-1]["key"] if leaf else items[-1]["last"]) if items else None}
    rows = [{"key": key, "value": save(value), "bytes": len(value)} for key, value in sorted(pairs.items())]
    layer = [node(0, part) for part in groups(rows)]
    height = 0
    while len(layer) > 1:
        height += 1
        layer = [node(height, part) for part in groups(layer)]
    return layer[0], blobs


def query(root, blobs, key):
    pages, values = [], []
    d = root
    while True:
        raw = blobs[d["hash"]]
        pages.append(raw)
        n = json.loads(raw)
        if n["height"] == 0:
            entry = next((x for x in n["items"] if x["key"] == key), None)
            if entry:
                values.append(blobs[entry["value"]])
            break
        child = next((x for x in n["items"] if x["first"] <= key <= x["last"]), None)
        if child is None:
            break
        d = child
    return {"binding": copy.deepcopy(BINDING), "root": copy.deepcopy(root), "key": key,
            "proof": {"pages": list(map(wire, pages)), "values": list(map(wire, values))}}


def add(name, arg, value=None, error=None, decodes=None, inject=None, upgrade=False):
    expected = None if error else {"found": value is not None, "value_hex": value.hex() if value is not None else None,
        "stats": {"pages": len(arg["proof"]["pages"]),
                  "page_bytes": sum(len(bytes.fromhex(x["raw_hex"])) for x in arg["proof"]["pages"]),
                  "value_bytes": len(value) if value is not None else 0}}
    cases.append({"name": name, "arg": copy.deepcopy(arg), "expected": expected, "error": error,
                  "decodes": decodes, "inject": inject, "upgrade": upgrade})


PERL = r'''
use strict;use warnings;use JSON::PP ();use Scalar::Util qw(refaddr);
require $ARGV[0];
my $j=JSON::PP->new->utf8->canonical;
my $decoder=\&MercuryChange::decode;
{package HistoryTestDeadline;use overload '""'=>sub{'owned-deadline'},fallback=>1;}
while(my $line=<STDIN>) {
 my $x=$j->decode($line);my $arg=$x->{arg};
 for my $field(qw(pages values)) {
  next unless ref($arg->{proof}) eq 'HASH' && ref($arg->{proof}{$field}) eq 'ARRAY';
  for(@{$arg->{proof}{$field}}) {$_=pack('H*',$_->{raw_hex}) if ref($_) eq 'HASH' && keys(%$_)==1 && exists $_->{raw_hex}}
 }
 utf8::upgrade($arg->{proof}{pages}[0]) if $x->{upgrade};
 my $before=$j->encode($arg);my $calls=0;my $sentinel=bless {},'HistoryTestDeadline';
 no warnings 'redefine';local *MercuryChange::decode=sub {
  $calls++;die $sentinel if ($x->{inject}//'') eq 'deadline';return $decoder->(@_);
 };
 my($out,$error);eval {$out=MercuryHistoryIndex::verify($arg);1} or $error=$@;
 my $result={decodes=>$calls,unchanged=>$j->encode($arg) eq $before?JSON::PP::true:JSON::PP::false};
 if(defined $error) {
  $result->{error}="$error";
  $result->{same_deadline}=ref($error) && refaddr($error)==refaddr($sentinel)?JSON::PP::true:JSON::PP::false;
 }else {
  $result->{result}={found=>$out->{found},value_hex=>defined($out->{value})?unpack('H*',$out->{value}):undef,stats=>$out->{stats}};
 }
 print $j->encode($result),"\n";
}
'''

if not (ROOT / "packaging/history-index.pl").exists():
    emit("module-available", False, "history-index.pl is not implemented")
    print(f"{passed} passed, {failed} failed")
    sys.exit(1)

# Direct-map expected results across page/height boundaries, deterministic samples.
for count in (0, 1, 16, 32, 33, 512, 1024, 1025, 16000, 64000, 80000):
    pairs = {f"l-{i*2:012d}": enc([i, str(i), True, None, "é"]) for i in range(count)}
    root, blobs = build(pairs)
    rng = random.Random(9066 + count)
    queries = ["0", "z", "l-000000000001"]
    if count:
        indices = {0, count // 2, count - 1}
        indices.update(rng.randrange(count) for _ in range(16))
        queries += [f"l-{i*2:012d}" for i in sorted(indices)]
        queries += [f"l-{i*2+1:012d}" for i in sorted(indices)]
    for key in queries:
        add(f"direct-map-{count}-{key}", query(root, blobs, key), pairs.get(key))

for count in (33, 32768):
    pairs = {f"a{i:012d}" + "x" * 138: b"typed:\x00\xff1\"1\"true" for i in range(count)}
    root, blobs = build(pairs)
    for key in (min(pairs), sorted(pairs)[count // 2], max(pairs), "z"):
        add(f"maximum-key-{count}-{key[:13]}", query(root, blobs, key), pairs.get(key))

root, blobs = build({f"k{i*2:05d}": enc({"n": i}) for i in range(1025)})
base = query(root, blobs, "k01024")
leafroot, leafblobs = build({"a": b"", "b": b"\x00\xff", "z": b"x" * 16384})
leaf = query(leafroot, leafblobs, "a")
for key, value in (("a", b""), ("b", b"\x00\xff"), ("z", b"x" * 16384)):
    add("exact-opaque-value-" + key, query(leafroot, leafblobs, key), value)


def modified(name, fn, error, source=base, decodes=None):
    arg = copy.deepcopy(source)
    fn(arg)
    add(name, arg, error=error, decodes=decodes)


def rewrite(arg, fn, raw_fn=None):
    n = json.loads(bytes.fromhex(arg["proof"]["pages"][0]["raw_hex"]))
    fn(n)
    raw = enc(n)
    if raw_fn:
        raw = raw_fn(raw)
    arg["proof"]["pages"][0] = wire(raw)
    arg["root"]["hash"] = sha(raw)


modified("raw-whitespace-hash-before-decode", lambda a: a["proof"]["pages"].__setitem__(0, wire(b" " + bytes.fromhex(a["proof"]["pages"][0]["raw_hex"]))), "page-hash", decodes=0)
modified("raw-key-order-hash-before-decode", lambda a: a["proof"]["pages"].__setitem__(0, wire(json.dumps(dict(reversed(list(json.loads(bytes.fromhex(a["proof"]["pages"][0]["raw_hex"])).items()))), sort_keys=False, separators=(',', ':')).encode())), "page-hash", decodes=0)
modified("non-json-hash-before-decode", lambda a: a["proof"]["pages"].__setitem__(0, wire(b"not JSON")), "page-hash", decodes=0)
modified("size-before-hash-and-decode", lambda a: a["proof"]["pages"].__setitem__(0, wire(b"x" * 16385)), "page-bytes", decodes=0)
modified("matching-hash-malformed-json", lambda a: rewrite(a, lambda n: None, lambda raw: b"{"), "invalid journal JSON", decodes=1)
modified("matching-hash-duplicate-json", lambda a: rewrite(a, lambda n: None, lambda raw: raw[:-1] + b',"height":2}'), "duplicate journal JSON", decodes=1)
modified("matching-hash-escaped-duplicate", lambda a: rewrite(a, lambda n: None, lambda raw: raw[:-1] + b',"heig\\u0068t":2}'), "duplicate journal JSON", decodes=1)
modified("unknown-page-field", lambda a: rewrite(a, lambda n: n.update(extra=1)), "page-fields", decodes=1)
modified("page-height-mismatch", lambda a: rewrite(a, lambda n: n.update(height=0)), "page-height", decodes=1)
modified("page-height-is-string", lambda a: rewrite(a, lambda n: n.update(height=str(n['height']))), "page-height", decodes=1)
modified("child-overlap-is-error", lambda a: rewrite(a, lambda n: n['items'][1].update(first=n['items'][0]['last'])), "page-order")
modified("child-count-mismatch", lambda a: rewrite(a, lambda n: n['items'][0].update(count=n['items'][0]['count']+1)), "page-descriptor")
modified("child-height-mismatch", lambda a: rewrite(a, lambda n: n['items'][0].update(height=0, count=16)), "child-height")
modified("child-extra-field", lambda a: rewrite(a, lambda n: n['items'][0].update(extra=1)), "descriptor-fields")
modified("underfull-internal-root", lambda a: rewrite(a, lambda n: n.update(items=n['items'][:1])), "page-fanout")
modified("overfull-page", lambda a: rewrite(a, lambda n: n.update(items=n['items']*33)), "page-fanout")
modified("leaf-duplicate-key", lambda a: rewrite(a, lambda n: n['items'][1].update(key=n['items'][0]['key'])), "page-order", source=leaf)
modified("leaf-key-too-long", lambda a: rewrite(a, lambda n: n['items'][0].update(key='x'*152)), "leaf-key", source=leaf)
modified("leaf-key-control", lambda a: rewrite(a, lambda n: n['items'][0].update(key='a\n')), "leaf-key", source=leaf)
modified("leaf-key-non-ascii", lambda a: rewrite(a, lambda n: n['items'][0].update(key='é')), "leaf-key", source=leaf)
modified("leaf-key-number", lambda a: rewrite(a, lambda n: n['items'][0].update(key=123)), "leaf-key", source=leaf)
modified("leaf-value-digest", lambda a: rewrite(a, lambda n: n['items'][0].update(value='z'*64)), "leaf-value", source=leaf)
modified("leaf-value-size", lambda a: rewrite(a, lambda n: n['items'][0].update(bytes=16385)), "leaf-value", source=leaf)
modified("leaf-value-size-string", lambda a: rewrite(a, lambda n: n['items'][0].update(bytes='0')), "leaf-value", source=leaf)

for field, value in (("schema", 2), ("schema", "1"), ("schema", True), ("project_id", "other"),
                     ("domain", "other"), ("collaboration_sha256", "b"*64)):
    modified("page-binding-"+field+"-"+str(value), lambda a, f=field, v=value: rewrite(a, lambda n: n['binding'].update({f:v})), "page-binding")
    modified("expected-binding-"+field+"-"+str(value), lambda a, f=field, v=value: a['binding'].update({f:v}), "binding")
for field, value in (("hash", "z"*64), ("height", 9), ("height", -1), ("height", "2"),
                     ("count", True), ("count", "1025"), ("count", 1), ("first", None), ("last", "0")):
    modified("root-descriptor-"+field+"-"+str(value), lambda a, f=field, v=value: a['root'].update({f:v}), "descriptor")
modified("missing-root-is-error", lambda a: a['proof'].update(pages=[]), "short-proof", decodes=0)
modified("short-child-is-error", lambda a: a['proof']['pages'].pop(), "short-proof")
modified("extra-page-is-error", lambda a: a['proof']['pages'].append(wire(b'{}')), "trailing-proof")
modified("too-many-pages", lambda a: a['proof'].update(pages=[wire(b'{}')]*10), "proof-shape", decodes=0)
modified("missing-value-is-error", lambda a: a['proof'].update(values=[]), "short-value-proof")
modified("changed-value-is-error", lambda a: a['proof'].update(values=[wire(b'bad')]), "value-hash-size")
modified("extra-value-is-error", lambda a: a['proof']['values'].append(wire(b'bad')), "proof-shape", decodes=0)
modified("extra-proof-field", lambda a: a['proof'].update(extra=1), "proof-shape", decodes=0)
modified("extra-argument", lambda a: a.update(validated=True), "arguments", decodes=0)
modified("query-empty", lambda a: a.update(key=''), "query-key", decodes=0)
modified("query-number", lambda a: a.update(key=123), "query-key", decodes=0)
modified("query-non-ascii", lambda a: a.update(key='é'), "query-key", decodes=0)
modified("query-too-long", lambda a: a.update(key='a'*152), "query-key", decodes=0)
add("byte-input-required", leaf, error="page-bytes", decodes=0, upgrade=True)
add("owned-deadline-propagates-unchanged", leaf, error="owned-deadline", decodes=1, inject="deadline")
# Same raw grammar with whitespace is valid when the trusted root commits it.
arg = copy.deepcopy(leaf)
rewrite(arg, lambda n: None, lambda raw: b'\n ' + raw + b' \n')
add("committed-whitespace-is-valid", arg, b'')
# A real internal range gap proves absence without fetching either child.
arg = query(root, blobs, "0")
add("verified-gap-absence", arg, None, decodes=1)
modified("missing-proof-for-absent-key-is-error", lambda a: a['proof'].update(pages=[]), "short-proof", source=arg, decodes=0)
# Numeric flags in metadata survive repeated verification and cache scopes.
add("repeat-after-errors-has-no-retained-authority", leaf, b'')

# A synthetic path reaches the format's maximum height. Unvisited descriptors
# commit sibling ranges but do not supply those objects: this is a path test,
# not a claim to have built/audited a 16**9-entry tree.
path_pages = []
items = [{"key": "0"*8+c, "value": sha(b"boundary"), "bytes": 8} for c in "0123456789abcdef"]
raw = enc({"binding": BINDING, "height": 0, "items": items})
path_pages.append(raw)
d = {"hash": sha(raw), "height": 0, "count": 16, "first": items[0]['key'], "last": items[-1]['key']}
for height in range(1, 9):
    items = [d]
    for c in "123456789abcdef":
        items.append({"hash": sha(f"unvisited-{height}-{c}".encode()), "height": height-1,
                      "count": 16**height, "first": "0"*(8-height)+c+"0"*height,
                      "last": "0"*(8-height)+c+"f"*height})
    raw = enc({"binding": BINDING, "height": height, "items": items})
    path_pages.append(raw)
    d = {"hash": sha(raw), "height": height, "count": 16**(height+1),
         "first": items[0]['first'], "last": items[-1]['last']}
maxproof = {"binding": copy.deepcopy(BINDING), "root": d, "key": "0"*9,
            "proof": {"pages": list(map(wire, reversed(path_pages))), "values": [wire(b"boundary")]}}
add("maximum-height-nine-page-proof", maxproof, b"boundary", decodes=9)
modified("maximum-height-short-proof-is-error", lambda a: a['proof']['pages'].pop(), "short-proof", source=maxproof, decodes=8)
modified("matching-hash-depth-limit", lambda a: rewrite(a, lambda n: None, lambda raw: b'{"x":'+b'['*70+b'0'+b']'*70+b'}'), "invalid journal JSON", decodes=1)
modified("matching-hash-invalid-utf8", lambda a: rewrite(a, lambda n: None, lambda raw: b'{"x":"\xff"}'), "invalid journal JSON", decodes=1)

with tempfile.TemporaryDirectory(prefix="history-index-") as td:
    env = {"PATH": "/usr/bin:/bin", "HOME": td, "TMPDIR": td, "PERL_JSON_PP_USE_B": MODE}
    p = subprocess.run(["perl", "-e", PERL, str(ROOT / "packaging/history-index.pl")],
                       input="".join(json.dumps(x) + "\n" for x in cases), text=True,
                       capture_output=True, env=env, timeout=120)
    emit("module-load-and-clean-process", p.returncode == 0 and not p.stderr, (p.returncode, p.stderr))
    lines = p.stdout.splitlines()
    emit("complete-response-count", len(lines) == len(cases), (len(lines), len(cases)))
    for case, line in zip(cases, lines):
        out = json.loads(line)
        ok = out.get("unchanged") is True
        if case["error"]:
            ok &= case["error"] in out.get("error", "") and "result" not in out
        else:
            ok &= out.get("result") == case["expected"] and "error" not in out
        if case["decodes"] is not None:
            ok &= out.get("decodes") == case["decodes"]
        if case["inject"] == "deadline":
            ok &= out.get("same_deadline") is True
        emit(case["name"], ok, out)
print(f"{passed} passed, {failed} failed", flush=True)
sys.exit(1 if failed else 0)
