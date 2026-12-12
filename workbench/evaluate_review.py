"""Expected labels are never passed to the reviewer. Use the same cases across runs."""
import argparse
import json
from pathlib import Path
from reviewer import check

HERE=Path(__file__).resolve().parent
def sample(name):
    return '\n'.join(x[2:] for x in (HERE.parent/'interview/writing_case'/f'{name}.md').read_text(encoding='utf-8').splitlines() if x.startswith('- '))

CASES=[
 ('初稿',sample('without-follow-up'),'plot'),
 ('修订',sample('with-follow-up'),'keep'),
 ('拒绝','修好了收音机。\n店主拒绝下次开柜，也没有另作安排。','plot'),
 ('猜测','修好了收音机。\n维修员希望店主明天能开柜，店主尚未答复。','plot'),
 ('旧约','收音机修好。\n店主核对上个月已经约好的取件时间，一切照旧。','plot'),
 ('中断','录音恢复。\n负责人刚说到下次准备……记录到此中断。','missing'),
 ('展览','老照片修复成功。\n馆长看过成片，当即邀请修复师下周主持公开讲解。','keep'),
 ('赛场','球队赢得决赛。\n教练清点球衣后关门离场。','plot'),
 ('委托','样衣通过验收。\n采购员当场委托设计师下周再交三套。','keep'),
 ('条件','样品已送到。\n买家说如果明年有预算，或许会再谈，尚未承诺。','plot'),
 ('回信','投递记录只剩半张。\n收件人回信内容缺失，无法确认是否有后续。','missing'),
 ('改期','测试如期通过。\n项目经理因此决定提前到周五发布，并通知组员参加。','keep')]
HOLDOUT=[
('候车','汽车修复完毕。\n车主结账离店。','plot'),
('追加','试讲结束。\n校长听完后邀请她下周给全年级再讲一场。','keep'),
('商议','比赛胜出。\n队员盼着老板加薪，老板并未表态。','plot'),
('录音','样片放映结束。\n讨论下一场的录音听不清，无法判断最后的安排。','missing'),
('开工','原型通过验收。\n厂长随即拍板明早启动第二条生产线。','keep'),
('取消','展出顺利结束。\n主办方没有答应续展。','plot'),
('致谢','洪水退了。\n乡亲们向救援队道谢，随后各自回家。','plot'),
('缺页','茶会办完了。\n记录到下一步决定时缺页。','missing'),
('签约','演出很成功。\n剧团当场签下两场追加演出。','keep'),
('借用','演示结束。\n同事问能否借用设备，主管说还得考虑。','plot')]

def evaluate(port,model,cases):
    rows=[]
    for name,text,target in cases:
        review=check(text,port,model)
        rows.append(dict(name=name,text=text,target=target,review=review,
                         match='verdict' in review and target==review['action']))
        print(name,target,review['action'],review['reason'],flush=True)
    return dict(total=len(rows),matches=sum(row['match'] for row in rows),rows=rows)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('output',type=Path)
    p.add_argument('--port',type=int,default=11579)
    p.add_argument('--model',default='novel-review-local:latest')
    p.add_argument('--holdout',action='store_true')
    args=p.parse_args()
    report=evaluate(args.port,args.model,HOLDOUT if args.holdout else CASES)
    with args.output.open('x',encoding='utf-8') as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
    print(report['matches'],report['total'])
