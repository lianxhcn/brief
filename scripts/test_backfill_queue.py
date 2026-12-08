"""Synthetic regressions: 16-day scope, actual conference clock and first short.

All materialized sources and publication events live in external temporary roots.
No network, repository content, private central state or delivery is changed.
"""
import copy
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from issue_dates import (CURRENT_BACKFILL_DECISION, issue_date_errors,
                         is_website_only_backfill, item_website_record_date)
from coverage_rules import coverage_errors
from post_queue import first_short_proof, public_first_short_errors
from test_website_only_backfill import fixture as old_fixture
from test_conference_policy import conference
from validate_issue import validate_wechat, validate_history


ASOF='2026-12-09T00:01:00+08:00'


def backfill(day='2026-11-23'):
    issue=old_fixture(day)
    issue.update(retrieved_date='2026-12-09',as_of=ASOF)
    issue['backfill'].update(decision_id=CURRENT_BACKFILL_DECISION,prepared_date='2026-12-09')
    return issue


def raw_write(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return hashlib.sha256(path.read_bytes()).hexdigest()


def actual_conference(**kw):
    item=conference(published_date='2026-11-20',deadline='2026-12-10',
                    event_date='2027-01-20',event_end_date='2027-01-22',
                    retrieved_date='2026-12-09',priority='core')
    item['review']=dict(source_url=item['official_url'],verified_at=ASOF,
                        mainland_confirmed=True,organizer_source_confirmed=True,
                        importance_reason='Synthetic important mainland conference')
    item.update(kw)
    return item


class SixteenDayTests(unittest.TestCase):
    def test_exact_sixteen_days_and_actual_record_day(self):
        with tempfile.TemporaryDirectory() as directory:
            for n in range(16):
                day=(date(2026,11,23)+timedelta(days=n)).isoformat();issue=backfill(day)
                self.assertEqual(issue_date_errors(issue),[],day)
                self.assertTrue(is_website_only_backfill(issue))
                self.assertEqual(item_website_record_date(issue,{}),'2026-12-09')
                errors=[];self.assertEqual(validate_wechat(issue,Path(directory),errors),[])
                self.assertEqual(errors,[])
        for day in ('2026-11-22','2026-12-09'):
            self.assertFalse(is_website_only_backfill(backfill(day)))

    def test_old_decision_never_acquires_expanded_scope(self):
        for day in ('2026-11-25','2026-12-08'):
            self.assertFalse(is_website_only_backfill(old_fixture(day)))
        issue=old_fixture();issue['conference_calls']=[actual_conference()]
        self.assertFalse(is_website_only_backfill(issue))

    def test_new_scope_keeps_source_cutoff_and_old_txt_protection(self):
        issue=backfill();issue['conference_calls']=[actual_conference(published_date='2026-11-24')]
        self.assertTrue(issue_date_errors(issue))
        with tempfile.TemporaryDirectory() as directory:
            target=Path(directory)/'2026-11-23.txt';target.write_bytes(b'keep old text')
            errors=[];validate_wechat(backfill(),Path(directory),errors)
            self.assertTrue(errors);self.assertEqual(target.read_bytes(),b'keep old text')

    def test_conference_uses_actual_review_clock(self):
        issue=backfill();issue['conference_calls']=[actual_conference()]
        self.assertEqual(issue_date_errors(issue),[])
        issue['conference_calls'][0]['deadline']='2026-12-08'
        self.assertFalse(is_website_only_backfill(issue))
        # The same deadline was open on the carrier date, which cannot rescue it.
        from conference_policy import conference_window
        self.assertTrue(conference_window(issue['conference_calls'][0],'2026-11-23')['actionable'])

    def test_conference_must_be_original_mainland_important_and_currently_verified(self):
        for field,value in [('mainland_confirmed',False),('organizer_source_confirmed',False),
                            ('importance_reason',''),('source_url','https://example.org/aggregate'),
                            ('verified_at','2026-12-08T23:00:00+08:00')]:
            issue=backfill();item=actual_conference();item['review'][field]=value
            issue['conference_calls']=[item]
            self.assertFalse(is_website_only_backfill(issue),(field,value))

    def test_new_scope_does_not_admit_results_fix(self):
        issue=backfill();issue['tools']=[dict(id='tool',published_date='2026-11-20',
            release_date='2026-11-20',retrieved_date='2026-12-09',review={'change_type':'results-fix'})]
        self.assertFalse(is_website_only_backfill(issue))

    def test_unknown_announcement_requires_original_dated_availability_evidence(self):
        issue=backfill('2026-11-28');item=actual_conference(published_date='unknown')
        issue['conference_calls']=[item]
        self.assertTrue(issue_date_errors(issue))
        item['date_evidence']=dict(publicly_available_by='2026-11-28',
            availability_evidence=dict(source_url='https://example.org/dated-observation',
                                       observed_at='2026-11-28T10:00:00+08:00',sha256='a'*64))
        before=copy.deepcopy(item)
        self.assertEqual(issue_date_errors(issue),[])
        self.assertEqual(item,before)
        self.assertEqual(item['published_date'],'unknown')
        issue['date']='2026-11-27'
        self.assertTrue(issue_date_errors(issue))





def queue_fixture():
    posts=[dict(id='p1',url='https://example.org/p1',date='2026-11-20',title='研究方法'),
           dict(id='p2',url='https://example.org/p2',date='2026-11-21',title='数据分析')]
    coverage=dict(policy_id=CURRENT_BACKFILL_DECISION,status='queue-managed',baseline='unknown',
        baseline_evidence=None,checked_to=ASOF,page_evidence=['Synthetic observed directory'],
        queue_evidence=dict(source='Synthetic fixture',locator='full observed list',sha256='a'*64),
        post_records=[dict(posts[0],decision='proposed',reason='Website arrangement'),
                      dict(posts[1],decision='deferred',reason='Split backlog across issues',
                           next_action='Compare for next explicitly dated issue')],
        required_post_ids=['p1'],deferred_post_ids=['p2'],unresolved_posts=[])
    return coverage,posts


class QueueTests(unittest.TestCase):
    def test_explicit_queue_accepts_evidenced_deferral_and_preserves_unknown(self):
        coverage,posts=queue_fixture();before=copy.deepcopy(coverage)
        self.assertEqual(coverage_errors(coverage,[],ASOF,posts,website_posts=['p1']),[])
        self.assertEqual(coverage,before)

    def test_old_call_and_missing_reason_next_action_or_evidence_remain_strict(self):
        for field in ('policy_id','queue_evidence'):
            coverage,posts=queue_fixture();coverage.pop(field)
            self.assertTrue(coverage_errors(coverage,['p1'],ASOF,posts))
        for field in ('reason','next_action'):
            coverage,posts=queue_fixture();coverage['post_records'][1].pop(field)
            self.assertTrue(coverage_errors(coverage,['p1'],ASOF,posts))

    def test_cannot_claim_complete_drop_observation_or_pretend_website_is_short(self):
        coverage,posts=queue_fixture();coverage['status']='complete'
        self.assertTrue(coverage_errors(coverage,['p1'],ASOF,posts))
        coverage,posts=queue_fixture();coverage['post_records'].pop()
        self.assertTrue(coverage_errors(coverage,['p1'],ASOF,posts))
        coverage,posts=queue_fixture();coverage['post_records'][1]['decision']='already-short'
        coverage['deferred_post_ids']=[]
        history=[dict(posts[1],events=[dict(kind='website',date='2026-12-09',evidence='Website only')])]
        self.assertTrue(coverage_errors(coverage,['p1'],ASOF,posts,history))

    def test_four_arranged_posts_cannot_bypass_cap(self):
        coverage,posts=queue_fixture()
        for n in (3,4):posts.append(dict(id='p'+str(n),url='https://example.org/p'+str(n),date='2026-11-22'))
        coverage['post_records']=[dict(p,decision='proposed',reason='Synthetic') for p in posts]
        coverage['required_post_ids']=[p['id'] for p in posts];coverage['deferred_post_ids']=[]
        self.assertTrue(coverage_errors(coverage,coverage['required_post_ids'],ASOF,posts))




def first_short_fixture(root):
    prior=backfill();prior['status']='published'
    post=dict(id='post-queue',url='https://example.org/post-queue',title='研究方法',
              published_date='2026-11-20',retrieved_date='2026-12-09',
              first_discovered_date='unknown',priority='core',page_note='Synthetic method overview',
              wechat_summary='Synthetic method overview',catalog={'section':'posts','tags':['计量方法','数据分析']})
    prior['lianxh_posts']=[post];path=root/'content/issues/2026-11-23.json'
    source_sha=raw_write(path,prior);key='lianxh_posts:post-queue'
    publication=dict(key=key,issue_date=prior['date'],publication_scope='website-only-backfill',
                     wechat_generated=False,website_record=True,live_verified=True,
                     website_first_published_at='2026-12-09T00:02:00+08:00',at='2026-12-09T00:02:00+08:00',
                     commit='synthetic-commit',formal_issue_sha256=source_sha,payload_snapshot=copy.deepcopy(post))
    old=dict(candidates={key:dict(id=post['id'],category='lianxh_posts',payload=copy.deepcopy(post),
                                 status='published',first_discovered='unknown')},publications=[publication])
    item=copy.deepcopy(post)
    issue=dict(date='2026-12-09',issue_type='daily',status='published',as_of='2026-12-09T00:03:00+08:00',lianxh_posts=[item])
    row=dict(id=item['id'],website_issue_date=prior['date'],issue_path=path.relative_to(root).as_posix(),
             issue_sha256=source_sha,publication_at=publication['website_first_published_at'],
             publication_commit=publication['commit'],reason='First short after website-only backfill')
    plan=dict(post_queue_review=dict(policy_id=CURRENT_BACKFILL_DECISION,reviewed_by='Synthetic reviewer',
                                    checked_at=issue['as_of'],items=[row]),
              conference_review=dict(reviewed_by='Synthetic reviewer',checked_at=issue['as_of'],
                                     compared_candidate_ids=[],decisions=[]))
    return prior,item,issue,old,plan


class PublicFirstShortTests(unittest.TestCase):
    def test_second_short_public_validation_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);prior,item,issue,old,plan=first_short_fixture(root)
            path=root/plan['post_queue_review']['items'][0]['issue_path']
            item['first_short']=first_short_proof(prior,prior['lianxh_posts'][0],hashlib.sha256(path.read_bytes()).hexdigest())
            raw_write(root/'content/issues/2026-12-08.json',dict(date='2026-12-08',status='published',lianxh_posts=[copy.deepcopy(item)]))
            self.assertTrue(public_first_short_errors(issue,item,root/'content/issues'))


if __name__=='__main__':unittest.main()
