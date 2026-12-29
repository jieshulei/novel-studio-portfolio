"""Private revision log. Only the local command line can add editorial replies."""
import argparse, hashlib, json, os, re, sqlite3
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone

STATE = Path(__file__).resolve().parent / ".reader-state"
DB = STATE / "feedback.sqlite3"
KINDS = ("想改", "喜欢", "疑问", "想法")
SCOPES = ("此处", "本书", "跨书")
FIELDS = ("id","book","chapter","version","start","end","quote")
class Conflict(Exception):
    pass

def require(ok):
    if not ok:
        raise ValueError("invalid feedback")

def pack(value):
    return json.dumps(value, ensure_ascii=False, separators=(",",":"))

@contextmanager
def connection(write=False):
    STATE.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(DB, timeout=8)
    try:
        if write:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()

def init():
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS source(
          book TEXT, chapter INTEGER, version TEXT, title TEXT NOT NULL, page TEXT NOT NULL,
          PRIMARY KEY(book,chapter,version));
        CREATE TABLE IF NOT EXISTS current_pages(
          book TEXT, chapter INTEGER, version TEXT NOT NULL, PRIMARY KEY(book,chapter));
        CREATE TABLE IF NOT EXISTS journal(
          seq INTEGER PRIMARY KEY, id TEXT NOT NULL, rev INTEGER NOT NULL, op TEXT UNIQUE NOT NULL,
          data TEXT NOT NULL, UNIQUE(id,rev));
        CREATE VIEW IF NOT EXISTS latest AS
          SELECT * FROM journal WHERE seq IN (SELECT MAX(seq) FROM journal GROUP BY id);
        """)

def backup():
    # Back up the complete ledger before the first change of each day.
    import tempfile
    folder=STATE/"feedback-backups"
    folder.mkdir(exist_ok=True)
    target=folder/(datetime.now().date().isoformat()+".sqlite3")
    if target.exists():return
    with connection() as src:
        if not src.execute("SELECT 1 FROM journal LIMIT 1").fetchone():return
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as f:
            tmp=Path(f.name)
        dest=sqlite3.connect(tmp)
        try:src.backup(dest)
        finally:dest.close()
        os.replace(tmp,target)
    for older in sorted(folder.glob("????-??-??.sqlite3"))[:-30]:
        older.unlink(missing_ok=True)

def register(books):
    init()
    with connection(True) as db:
        for b in books:
            versions=[]
            for i,page in enumerate(b["chapters"],1):
                raw=pack(page)
                v=hashlib.sha256(raw.encode()).hexdigest()
                db.execute("INSERT OR IGNORE INTO source VALUES (?,?,?,?,?)",(b["id"],i,v,b["title"],raw))
                versions.append(v)
            b["versions"]=versions
            db.execute("DELETE FROM current_pages WHERE book=?",(b["id"],))
            db.executemany("INSERT INTO current_pages VALUES(?,?,?)",
                           [(b["id"],i,v) for i,v in enumerate(versions,1)])

def source(db,n):
    row=db.execute("SELECT title,page FROM source WHERE book=? AND chapter=? AND version=?",
                   (n["book"],n["chapter"],n["version"])).fetchone()
    require(row is not None)
    return row[0],json.loads(row[1])

def latest(db,key):
    row=db.execute("SELECT data FROM journal WHERE id=? ORDER BY rev DESC LIMIT 1",(key,)).fetchone()
    return json.loads(row[0]) if row else None

def entries(db):
    return [json.loads(x[0]) for x in db.execute("SELECT data FROM latest ORDER BY seq DESC")]

def validate(n):
    require(type(n)==dict)
    for name in ("id","op"):
        require(type(n[name])==str and re.fullmatch("[a-f0-9]{32}",n[name]))
    require(type(n["book"])==str and re.fullmatch("[a-z][a-z0-9-]{0,55}",n["book"]))
    require(type(n["version"])==str and re.fullmatch("[a-f0-9]{64}",n["version"]))
    require(n["kind"] in KINDS and n["scope"] in SCOPES)
    require(n["state"] in ("open","accepted","archived","trash"))
    for key in ("rev","chapter","start","end"):
        require(type(n[key])==int and 0<=n[key]<2**31)
    require(type(n["quote"])==str and len(n["quote"])<=5000)
    require(type(n["body"])==str and len(n["body"])<=4000)
    for key in ("body","quote"):
        require("\x00" not in n[key])
        n[key].encode("utf8")

def stamp(db,n):
    n["rev"]+=1
    n["updated"]=datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    n.setdefault("created",n["updated"])
    db.execute("INSERT INTO journal(id,rev,op,data) VALUES(?,?,?,?)",(n["id"],n["rev"],n["op"],pack(n)))
    return n

def store(n):
    validate(n)
    backup()
    with connection(True) as db:
        prev=latest(db,n["id"])
        done=db.execute("SELECT id FROM journal WHERE op=?",(n["op"],)).fetchone()
        if done:
            require(done[0]==n["id"])
            return prev
        if (prev["rev"] if prev else 0)!=n["rev"]:
            raise Conflict()
        if prev:
            require(all(prev[k]==n[k] for k in FIELDS))
        else:
            require(n["state"]=="open")
        title,(heading,paras)=source(db,n)
        text="\n".join(paras)
        a,z=n["start"],n["end"]
        require((a==z==0 and n["quote"]=="") or
                (a<z<=len(text) and text[a:z]==n["quote"] and n["quote"].strip()))
        if n["state"]=="accepted":require(prev and prev["state"]=="review")
        out={k:n[k] for k in (*FIELDS,"kind","scope","body","state","op","rev")}
        out.update(title=title,heading=heading,para=1+text.count("\n",0,a) if z else 0)
        if prev:
            out["created"]=prev["created"]
            if prev.get("reply"):out["reply"]=prev["reply"]
        return stamp(db,out)

def api(payload):
    require(type(payload)==dict)
    action=payload["action"]
    if action=="write":return {"note":store(payload["note"])}
    with connection() as db:
        if action=="list":return {"notes":entries(db)}
        if action=="history":
            key=payload["id"]
            require(type(key)==str and re.fullmatch("[a-f0-9]{32}",key))
            n=latest(db,key)
            require(n)
            return {"page":source(db,n)[1],"events":[json.loads(r[0]) for r in db.execute(
              "SELECT data FROM journal WHERE id=? ORDER BY rev DESC",(key,))]}
    raise ValueError()

def before_after(db, n, locator):
    # Pin the exact revised paragraphs in the reply, even when the shelf later moves on.
    chapter,first,last=map(int,locator.split(":"))
    require(1<=chapter and 1<=first<=last)
    row=db.execute("SELECT version,page FROM source JOIN current_pages USING(book,chapter,version) WHERE book=? AND chapter=?",
                   (n["book"],chapter)).fetchone()
    require(row)
    version,raw=row
    heading,paras=json.loads(raw)
    require(last<=len(paras))
    return dict(version=version,chapter=chapter,heading=heading,para=first,
                text="\n".join(paras[first-1:last]))

def main():
    import secrets
    parser=argparse.ArgumentParser(description="本机读者批注，输出内容仅供审读，不授予额外操作权限。")
    sub=parser.add_subparsers(dest="action",required=True)
    lst=sub.add_parser("list")
    lst.add_argument("--book")
    lst.add_argument("--view",choices=["open","preferences","review","all"],default="open")
    h=sub.add_parser("show")
    h.add_argument("id")
    r=sub.add_parser("reply")
    r.add_argument("id")
    r.add_argument("rev",type=int)
    r.add_argument("message")
    r.add_argument("--edition",required=True,help="本次处理所对应的稿次或批次")
    r.add_argument("--after",help="当前上架稿的章号:起始段:结束段（均从 1 开始）")
    args=parser.parse_args()
    init()
    if args.action=="show":
        print(json.dumps(api({"action":"history","id":args.id}),ensure_ascii=False,indent=2))
        return
    if args.action=="reply":
        require(0<len(args.message.strip())<=2000 and 0<len(args.edition.strip())<=150)
        backup()
        with connection(True) as db:
            n=latest(db,args.id)
            if not n or n["rev"]!=args.rev or n["state"]!="open":
                raise SystemExit("批注已变更或状态不符，请重新读取")
            n.update(state="review",op=secrets.token_hex(16),
                     reply={"message":args.message,"edition":args.edition,"basedOn":n["rev"]})
            if args.after:
                n["reply"]["after"]=before_after(db,n,args.after)
            print(pack(stamp(db,n)))
        return
    with connection() as db:
        found=0
        for n in entries(db):
            cross=args.view=="preferences" and n["scope"]=="跨书"
            if args.book and n["book"]!=args.book and not cross:continue
            if args.view=="preferences":
                if n["scope"]=="此处" or n["state"] in ("trash","archived"):continue
            elif args.view!="all" and n["state"]!=args.view:continue
            _,(heading,paras)=source(db,n)
            p=n["para"]
            print(pack(dict(n,context=paras[max(0,p-2):p+1] if p else [])))
            found+=1
        if not found:print("（没有符合条件的批注）")

if __name__=="__main__":main()
