"""Separate the issue's content date from actual review and backfill dates."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit

CATEGORIES = ('lianxh_posts', 'papers', 'tools', 'research_resources', 'conference_calls')
CST = timezone(timedelta(hours=8))
WEBSITE_ADDITION_SCOPE = {'conf-cfrn-11592': '2026-11-08', 'conf-cfrn-11593': '2026-11-10'}


# Decision identities remain independent: the old two-day scope never expands.
WEBSITE_ONLY_BACKFILL_DECISION = 'D-20261128-01'
WEBSITE_ONLY_BACKFILL_DATES = {'2026-11-23', '2026-11-24'}
WEBSITE_ONLY_BACKFILL_NOT_BEFORE = '2026-11-28'
CURRENT_BACKFILL_DECISION = 'D-20261209-01'
WEBSITE_ONLY_BACKFILL_SCOPES = {
    WEBSITE_ONLY_BACKFILL_DECISION: (frozenset(WEBSITE_ONLY_BACKFILL_DATES), WEBSITE_ONLY_BACKFILL_NOT_BEFORE),
    CURRENT_BACKFILL_DECISION: (frozenset((date(2026, 11, 23) + timedelta(days=n)).isoformat()
                                        for n in range(16)), '2026-12-09'),
}


def backfill_source_date(issue: dict, item: dict, category: str) -> date:
    """Unknown publication remains unknown; a dated observation bounds availability.

    Only the new conference scope can use this alternative. The stable private
    chain separately binds the observation bytes and same-edition review.
    """
    field='release_date' if category=='tools' else 'published_date'
    if not (category=='conference_calls' and item.get(field)=='unknown'
            and issue.get('backfill',{}).get('decision_id')==CURRENT_BACKFILL_DECISION):
        return exact_date(item.get(field))
    basis=item.get('date_evidence',{})
    if not isinstance(basis,dict):raise ValueError('会议日期依据须为明确记录')
    evidence=basis.get('availability_evidence',{})
    bound=exact_date(basis.get('publicly_available_by'))
    if not isinstance(evidence,dict):raise ValueError('会议缺有日期公开观察证据')
    observed=datetime.fromisoformat(evidence.get('observed_at',''))
    if not isinstance(evidence.get('source_url'),str):raise ValueError('会议公开观察缺原 URL')
    source=urlsplit(evidence['source_url'])
    if (observed.tzinfo is None or observed>datetime.now(CST)
            or observed.astimezone(CST).date()>bound
            or source.scheme not in {'http','https'} or not source.netloc
            or not re.fullmatch(r'[a-fA-F0-9]{64}',str(evidence.get('sha256','')))):
        raise ValueError('会议公开可得上界缺实际带时区观察、原 URL 或 SHA-256')
    return bound


def website_only_backfill_errors(issue: dict) -> list[str]:
    backfill = issue.get('backfill')
    if not isinstance(backfill, dict) or 'website_only' not in backfill:
        return []
    errors = []
    if backfill.get('website_only') is not True:
        errors.append('website_only must be the boolean true')
    decision=backfill.get('decision_id')
    scope = WEBSITE_ONLY_BACKFILL_SCOPES.get(decision) if isinstance(decision,str) else None
    if scope is None:
        errors.append('Website-only backfill lacks its exact authorization decision')
    if scope is not None and issue.get('date') not in scope[0]:
        errors.append('Website-only backfill date is outside its authorized editions')
    prepared = None
    try:
        prepared = exact_date(backfill.get('prepared_date'))
        if not exact_date(scope[1] if scope else WEBSITE_ONLY_BACKFILL_NOT_BEFORE) <= prepared <= datetime.now(CST).date():
            raise ValueError('actual preparation must be on/after authorization and not in the future')
    except (TypeError, ValueError) as exc:
        errors.append('Website-only backfill preparation: ' + str(exc))
    def retrieval_errors(value, label):
        try:
            retrieved = exact_date(value)
            if retrieved > datetime.now(CST).date() or (prepared is not None and retrieved > prepared):
                raise ValueError('retrieval cannot be after actual preparation or in the future')
        except (TypeError, ValueError) as exc:
            errors.append(label + ': ' + str(exc))
    retrieval_errors(issue.get('retrieved_date'), 'Website-only issue retrieval')
    if issue.get('issue_type') != 'daily' or issue.get('editorial_version') != 2 or issue.get('website_version') != 3:
        errors.append('Website-only backfill requires the current daily editorial and website versions')
    if not isinstance(backfill.get('reason'), str) or not backfill['reason'].strip():
        errors.append('Website-only backfill requires its factual reason')
    if issue.get('release_snapshot'):
        errors.append('Website-only backfill cannot invent a prior WeChat release snapshot')
    if decision==CURRENT_BACKFILL_DECISION and len(issue.get('lianxh_posts',[]))>3:
        errors.append('Backlog website arrangements must not exceed three posts per edition')
    if decision==CURRENT_BACKFILL_DECISION and not issue.get('as_of'):
        errors.append('The current backfill requires its actual timezone-aware evaluation moment')
    if issue.get('conference_calls') and backfill.get('decision_id') != CURRENT_BACKFILL_DECISION:
        errors.append('This narrow website-only backfill does not admit conferences')
    elif issue.get('conference_calls'):
        from conference_policy import conference_window
        for item in issue['conference_calls']:
            label = item.get('id', '<unknown>')
            review = item.get('review', {})
            if not (review.get('mainland_confirmed') is True
                    and review.get('organizer_source_confirmed') is True
                    and review.get('importance_reason')
                    and item.get('official_url') == review.get('source_url')):
                errors.append(label + ': backfill conference requires reviewed mainland importance and original organizer evidence')
            try:
                actual = issue.get('as_of') or (prepared.isoformat() if prepared else '')
                if item.get('status') != 'open' or conference_window(item, actual)['actionable'] is not True:
                    errors.append(label + ': backfill conference must remain actionable at its actual review time')
                if exact_date(item.get('retrieved_date')) != prepared or not str(review.get('verified_at', '')).startswith(prepared.isoformat()):
                    errors.append(label + ': backfill conference needs actual preparation-day verification')
            except (KeyError, TypeError, ValueError, AttributeError):
                errors.append(label + ': invalid actual conference review clock')
    for category in CATEGORIES:
        for item in issue.get(category, []):
            label = item.get('id', '<unknown>')
            retrieval_errors(item.get('retrieved_date'), label)
            first = item.get('first_discovered_date')
            if first and first != 'unknown':
                try:
                    observed = exact_date(first)
                    if observed > datetime.now(CST).date() or (prepared is not None and observed > prepared):
                        raise ValueError('first discovery is after actual preparation or in the future')
                except (TypeError, ValueError) as exc:
                    errors.append(label + ': ' + str(exc))
            verified = item.get('review', {}).get('verified_at')
            if verified:
                try:
                    moment = datetime.fromisoformat(verified)
                    if moment.tzinfo is None or moment > datetime.now(CST) or (prepared is not None and moment.astimezone(CST).date() > prepared):
                        raise ValueError('verification needs its real timezone-aware nonfuture moment, no later than preparation')
                    if issue.get('as_of'):
                        evaluated=datetime.fromisoformat(issue['as_of'])
                        if evaluated.tzinfo is None or moment>evaluated:
                            raise ValueError('verification cannot be after the actual evaluation moment')
                except (TypeError, ValueError) as exc:
                    errors.append(label + ': ' + str(exc))
            if item.get('review', {}).get('change_type') == 'results-fix':
                errors.append(label + ': results-fix needs its ordinary dedicated review; excluded here')
    if issue.get('as_of'):
        try:
            evaluated = datetime.fromisoformat(issue['as_of'])
            if evaluated.tzinfo is None or evaluated > datetime.now(CST) or (prepared is not None and evaluated.astimezone(CST).date() != prepared):
                raise ValueError('as_of must retain a real timezone-aware preparation-day evaluation, consistent with the existing backfill gate')
        except (TypeError, ValueError) as exc:
            errors.append('Website-only backfill: ' + str(exc))
    return errors


def is_website_only_backfill(issue: dict) -> bool:
    backfill = issue.get('backfill')
    return (isinstance(backfill, dict) and backfill.get('website_only') is True
            and not website_only_backfill_errors(issue))


def exact_date(value: object) -> date:
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise ValueError('日期须明确为 YYYY-MM-DD')
    return date.fromisoformat(value)


def review_date(issue: dict) -> date:
    """Return the actual review day; reject conflicting date aliases."""
    content_day = exact_date(issue.get('date'))
    aliases = [exact_date(issue[key]) for key in ('revised_date', 'revision_date') if issue.get(key)]
    if aliases and any(day != aliases[0] for day in aliases):
        raise ValueError('revised_date 与 revision_date 不一致')
    if 'backfill' in issue:
        backfill = issue['backfill']
        if not isinstance(backfill, dict) or not isinstance(backfill.get('reason'), str) or not backfill['reason'].strip():
            raise ValueError('backfill 须提供 prepared_date 和非空 reason')
        actual_day = exact_date(backfill.get('prepared_date'))
        if actual_day < content_day:
            raise ValueError('补录日期不得早于内容所属日期')
        if actual_day > datetime.now(CST).date():
            raise ValueError('补录日期不得在未来')
        if aliases and any(day != actual_day for day in aliases):
            raise ValueError('修订日期须与 backfill.prepared_date 一致')
    else:
        actual_day = aliases[0] if aliases else content_day
    if actual_day < content_day:
        raise ValueError('核验或修订日期不得早于内容所属日期')
    return actual_day


def item_evaluation_as_of(issue: dict, item: dict, default=None) -> str:
    """A website-only addition has its own review clock; original items keep theirs."""
    if 'website_addition' in item:
        return item['website_addition']['evaluated_at']
    return default or issue.get('as_of') or review_date(issue).isoformat()


def item_website_record_date(issue: dict, item: dict) -> str:
    """Dated public record, not proof of successful deployment or an online moment."""
    if 'website_addition' in item:
        return exact_date(item['website_addition']['added_date']).isoformat()
    if is_website_only_backfill(issue):
        # A public record day is not live deployment proof. The private ledger
        # retains the exact first successful website publication moment.
        return review_date(issue).isoformat()
    return exact_date(issue['date']).isoformat()


def item_evaluation_date(issue: dict, item: dict, default=None) -> date:
    value=item_evaluation_as_of(issue,item,default)
    if len(value)==10:return exact_date(value)
    actual=datetime.fromisoformat(value)
    if actual.tzinfo is None:raise ValueError('实际评估时刻须带时区')
    return actual.astimezone(CST).date()


def website_addition_errors(issue: dict) -> list[str]:
    """D-20261111-02 is a two-item exception, never a general backdating mode."""
    errors=[]
    for category in CATEGORIES:
        for item in issue.get(category, []):
            if 'website_addition' not in item:continue
            label=item.get('id','<unknown>')
            addition=item['website_addition']
            try:
                if 'backfill' in issue or review_date(issue)!=exact_date(issue.get('date')):
                    raise ValueError('局部网站补充不得移动整期核验日期或启用整期补刊')
                if issue.get('as_of'):
                    original=datetime.fromisoformat(issue['as_of'])
                    if original.tzinfo is None or original.astimezone(CST).date()!=exact_date(issue['date']):
                        raise ValueError('局部网站补充不得移动原期次 as_of')
            except (KeyError,TypeError,ValueError) as exc:
                errors.append(label+': '+str(exc))
            if (category!='conference_calls' or item.get('priority')!='extended'
                    or WEBSITE_ADDITION_SCOPE.get(label)!=issue.get('date')):
                errors.append(label+': 网站补充超出 D-20261111-02 指定会议、期次或 extended 范围')
            try:
                if not isinstance(addition,dict) or addition.get('decision_id')!='D-20261111-02':
                    raise ValueError('缺少明确决定身份')
                added=exact_date(addition.get('added_date'))
                actual=datetime.fromisoformat(addition['evaluated_at'])
                if actual.tzinfo is None or actual.astimezone(CST).date()!=added:
                    raise ValueError('实际评估时刻须带时区且与补充日期一致')
                if added.isoformat()!='2026-11-11' or added<=exact_date(issue.get('date')) or actual>datetime.now(CST):
                    raise ValueError('补充日期或实际评估时刻不符合本次范围')
                if not item.get('event_id'):raise ValueError('会议缺少稳定同届身份')
                if item.get('retrieved_date') and exact_date(item['retrieved_date'])>added:
                    raise ValueError('核验日期晚于补充日期')
                verified=item.get('review',{}).get('verified_at')
                if verified:
                    checked=datetime.fromisoformat(verified)
                    if checked.tzinfo is None or checked>actual:raise ValueError('会议核验时刻晚于实际评估或缺少时区')
            except (KeyError,TypeError,ValueError) as exc:
                errors.append(label+': 网站补充日期口径：'+str(exc))
    return errors


def issue_date_errors(issue: dict) -> list[str]:
    """Validate backfill facts without changing historical or ordinary issues."""
    try:
        actual_day = review_date(issue)
        content_day = exact_date(issue.get('date'))
    except (TypeError, ValueError) as exc:
        return ['期次日期口径：' + str(exc)]
    errors = website_addition_errors(issue) + website_only_backfill_errors(issue)
    if 'backfill' not in issue:
        return errors
    if issue.get('retrieved_date'):
        try:
            if exact_date(issue['retrieved_date']) > actual_day:
                errors.append('期次 retrieved_date 晚于实际补录日期')
        except ValueError:
            errors.append('期次 retrieved_date 日期格式不合法')
    for category in CATEGORIES:
        for item in issue.get(category, []):
            label = item.get('id', '<unknown>')
            source_field = 'release_date' if category == 'tools' else 'published_date'
            for field in (source_field, 'retrieved_date'):
                if not item.get(field):
                    errors.append(f'{label}: 补刊缺少 {field}，不能确认所属日或实际核验日')
            for field in ('published_date', 'release_date', 'retrieved_date', 'added_date'):
                if not item.get(field):
                    continue
                try:
                    # 补刊需要日精度，不能把未知日补成月初来通过所属日截止。
                    when = (backfill_source_date(issue,item,category)
                            if field==source_field else exact_date(item[field]))
                    limit = content_day if field in ('published_date', 'release_date') else actual_day
                    if when > limit:
                        label_date = '内容所属日期，不得倒填' if field in ('published_date', 'release_date') else '实际补录日期'
                        errors.append(f'{label}: {field} 晚于{label_date}')
                except (TypeError, ValueError):
                    errors.append(f'{label}: {field} 日期格式不合法')
    return errors
