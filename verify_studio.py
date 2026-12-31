"""Offline acceptance scenario. Uses temporary fixtures; never opens a real reader or a model."""
import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILL = Path("SKILL/fanqie-fiction-studio")
IDS = ("sample-red", "sample-blue", "sample-green")


def expect(value, message):
    if not value:
        raise AssertionError(message)


def rejects(action, fragment):
    try:
        action()
    except ValueError as err:
        expect(fragment in str(err), str(err))
        return
    raise AssertionError("Unexpected success: " + fragment)


def sandbox(tmp):
    # Copy source only. Deliberately exclude books, user configuration and session data.
    for rel in [Path("接手.py"), Path("MODEL-ROUTING.md"), SKILL/"SKILL.md",
                *[Path("随身书架")/f for f in ("annotations.py", "reviewed.py")],
                *[p.relative_to(ROOT) for p in (ROOT/SKILL/"scripts").glob("*.py")]]:
        dest=tmp/rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT/rel,dest)


def verify(tmp):
    sys.path.insert(0,str(tmp))
    import 接手 as start
    import book_scope as scope
    import task_inputs as ti
    import unit_delivery as ud
    import reviewed
    import annotations

    def put(p, data):
        p.parent.mkdir(parents=True,exist_ok=True)
        if not isinstance(data,str):
            data=json.dumps(data,ensure_ascii=False,indent=2)
        p.write_text(data,encoding="utf8",newline="\n")
        return p

    routes={key:dict(alias=key[7:],title="Fixture "+key,root="books/"+key,
                     entry="READ.md",area="drafts",series="units",active=True,
                     materials="materials.json") for key in IDS}
    put(tmp/"分书.json",routes)
    expect(scope.STUDIO==tmp and annotations.DB.is_relative_to(tmp),"unexpected workspace")
    annotations.init()
    catalog={}
    for key,c in scope.routes().items():
        root=c['root']
        area=c['area']
        guide=put(root/'接手.md',f"**主笔参考 · {key}**　仅用于本分支的测试标记 {key}")
        task=put(area/'task.md',f"书架 ID {key}。检查展柜钥匙的交接记录。")
        source=put(root/"evidence.txt","样本编号 "+key+"\n记录中仅取消了归还备用钥匙，没有取消打开展柜。\n")
        selector=f"voice={source}#L1-L2"
        record,_=ti.parse_input(selector)
        put(root/"materials.json",dict(schema=1,scope=key,materials=[
            dict(id="decision",kind="story",tags=["展柜+钥匙"],title="同物件的两项决定",
                 when_to_use="核对钥匙的用途",body="分别确认两项决定，不能见到相同名词就合并。",
                 sources=[dict(input=selector,selected_sha256=record['selected_sha256'])])]))
        def build(dest):
            return ti.build(Namespace(task=task,skill=tmp/SKILL/"SKILL.md",output=dest,
                input=[],lesson=[],catalog=root/"materials.json",material=["decision"]))
        pack=area/'packet.md'
        build(pack)
        body=ti.readable_body(pack.read_text(encoding="utf8"))
        expect(body.count('**主笔参考')==1 and key in body and '取消了归还' in body,"selected material")
        expect(not any(other in body for other in IDS if key!=other),"foreign book in packet")
        prose=put(area/'fixture.md',f"# 第一章 {key}\n\n测试状态：展柜已开，备用钥匙保留。\n")
        review=put(area/'review.md',"DECISION: PASS\n模拟验收字段，仅供测试程序验证绑定。")
        ti.bind_review(Namespace(review=review,input=['prose='+str(prose),'task='+str(pack)]))
        facts=put(area/'facts.json',dict(stop_point="展柜钥匙用途已核对。",
             happened=["展柜已开。"],pending_payoffs=["核对展柜钥匙保管人。"],author_decisions=["示例待确认。"]))
        # Simulated IDs test the receipt format only. Do not sign or publish this as a real review.
        result=ud.receive(c['series'],1,pack,prose,review,facts,"fixture-writer","fixture-reader")
        unit=Path(result['receipt']).parent
        expect(ud.resume(c['series'])['next_unit']==2,"handoff")
        put(root/'READ.md',"[当前连读](drafts/units/unit-0001/candidate.md)\n[当前交接](drafts/units/unit-0001/handoff.json)\n")
        data=reviewed.epub(key,list(reviewed.parse_text(prose.read_text(encoding="utf8")).values()))
        epub=area/'fixture.epub'
        epub.write_bytes(data)
        catalog[key]=dict(epub=epub.relative_to(tmp).as_posix().replace('books/','../books/',1),
                          sha256=reviewed.digest(data),receipt=ud.history(c['series'])[2])
        other=scope.routes()[next(k for k in IDS if k!=key)]
        rejects(lambda:scope.check(key,series=other['series']),"交付序列")
        rejects(lambda:scope.check(key,sources=[dict(path=other['root']/'READ.md',role='facts')]),"其他作品")
        original=source.read_bytes()
        put(source,"样本变更\n内容不同\n")
        try:
            expect(not ti.check_content(pack.read_text(encoding='utf8'))['ok'],"stale source")
            rejects(lambda:build(area/'changed.md'),"material_evidence_changed")
        finally:
            source.write_bytes(original)
        expect(ti.check_content(pack.read_text(encoding='utf8'))['ok'], "restored source")
        print(key, "· 本书选段已绑定，拒绝其他书的序列与前情，拒绝换版原段，恢复后通过")

    put(tmp/'随身书架'/'书目.json',catalog)
    def query(*args):
        return subprocess.check_output([sys.executable,'-B','-X','utf8',str(tmp/'接手.py'),*args],
                                       cwd=tmp,encoding='utf8',stderr=subprocess.STDOUT)
    for key in IDS:
        full=query(key,'--备写')
        expect('【接手结束】' in full and full.count('【案例结束】')==1 and
               not any(other in full for other in IDS if key!=other),"handoff isolation")
        expect('【案例结束】' not in query(key,'--简'),"material in status")
        expect('未命中' in query(key,'--问题','只检查目录'),"unexpected retrieval")
        expect('展柜已开' in query(key,'--读','1'),"wrong page")
    print(query('核对全部').strip())
    first=IDS[0]
    c=scope.routes()[first]
    facts=scope.pointer(c,'当前交接')
    with contextlib.redirect_stdout(io.StringIO()):
        rejects(lambda:start.verify(c,dict(catalog[first],receipt='old'),scope.pointer(c,'当前连读'),
             facts,ud.history(c['series'])),"未同步")
    # Exercise the actual resume command. No in-memory patch can mask stale disk state.
    shelf = tmp / '随身书架' / '书目.json'
    original = shelf.read_bytes()
    put(shelf, {**catalog, first: dict(catalog[first], receipt="old")})
    try:
        try:
            query(first, '--备写')
        except subprocess.CalledProcessError as error:
            expect('未同步' in error.output and '【案例结束】' not in error.output,
                   'wrong rejection or evidence exposed before verification')
        else:
            raise AssertionError("stale receipt reached the next task")
        expect(ud.history(c['series'])[2] == catalog[first]['receipt'], "receipt changed")
        print("中断模拟 · 书架回执落后，接手进程拒绝备写，已接回记录不变")
    finally:
        shelf.write_bytes(original)
    expect('【案例结束】' in query(first, '--备写'), 'resume after synchronization')
    print("恢复 · 对齐回执后，新进程能再次选材")
    print("PASS · disposable fixtures only. No live AI review, network or publication.")


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix="novel-studio-review-") as work:
        tmp=Path(work).resolve()
        sandbox(tmp)
        verify(tmp)
