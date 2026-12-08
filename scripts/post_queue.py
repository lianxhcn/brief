"""Evidence for a first short-version appearance after website-only backfill."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from issue_dates import CURRENT_BACKFILL_DECISION, is_website_only_backfill


def payload_sha256(item):
    return hashlib.sha256(json.dumps(item,ensure_ascii=False,sort_keys=True,
                                    separators=(',',':')).encode('utf-8')).hexdigest()


def first_short_proof(prior_issue, prior_item, issue_sha256):
    return dict(decision_id=CURRENT_BACKFILL_DECISION,
                website_issue_date=prior_issue['date'],
                website_issue_sha256=issue_sha256,
                website_payload_sha256=payload_sha256(prior_item))


def first_short_errors(issue, item, prior_issue, prior_sha256):
    """Public proof binds the original ID, URL, dates and whole website payload."""
    errors=[]
    if (issue.get('issue_type')!='daily' or is_website_only_backfill(issue)
            or item.get('priority')!='core'):
        errors.append('首次短版渠道补齐仅限普通 daily 的 core 推文')
    originals=[p for p in prior_issue.get('lianxh_posts',[]) if p.get('id')==item.get('id')]
    if not (is_website_only_backfill(prior_issue) and prior_issue.get('status')=='published'
            and prior_issue.get('date','')<issue.get('date','') and len(originals)==1):
        return errors+['首次短版缺同 ID 的已发布网站补刊原稿']
    previous=originals[0]
    if item.get('first_short')!=first_short_proof(prior_issue,previous,prior_sha256):
        errors.append('首次短版证明未绑定原网站期次及完整 payload 指纹')
    for field in ('id','url','title','published_date','first_discovered_date','added_date'):
        if item.get(field)!=previous.get(field):errors.append('首次短版不得改变原字段：'+field)
    return errors


def public_first_short_errors(issue, item, history_dir):
    """Read-only public validation; private live proof is checked before approval."""
    proof=item.get('first_short')
    if not isinstance(proof,dict):return ['首次短版证明格式无效']
    day=proof.get('website_issue_date','')
    if not isinstance(day,str) or len(day)!=10 or any(x not in '0123456789-' for x in day):
        return ['首次短版原网站日期格式无效']
    path=Path(history_dir)/(day+'.json')
    if not path.is_file():return ['首次短版原网站期次不存在']
    raw=path.read_bytes()
    try:prior=json.loads(raw.decode('utf-8-sig'))
    except (ValueError,UnicodeError):return ['首次短版原网站期次无法解析']
    errors=first_short_errors(issue,item,prior,hashlib.sha256(raw).hexdigest())
    from trial_selection import identities
    for p in Path(history_dir).glob('*.json'):
        try:old=json.loads(p.read_text(encoding='utf-8-sig'))
        except (ValueError,UnicodeError):continue
        if old.get('date')==issue.get('date') or old.get('status')!='published':continue
        if old.get('date','')>=issue.get('date',''):continue
        if is_website_only_backfill(old):continue
        if any(identities(x)&identities(item) and x.get('priority')=='core'
               for x in old.get('lianxh_posts',[])):
            errors.append('该推文已有正式 core 短版，不能再次渠道补齐')
    return errors
