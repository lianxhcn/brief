"""Website-only backfill exemptions never weaken ordinary daily validation.

Synthetic examples only; no private evidence, network, editorial production,
shared delivery, or repository data files are needed by these tests.
"""
import copy
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import tempfile
import unittest

from issue_dates import issue_date_errors, is_website_only_backfill
from validate_issue import validate_wechat


def fixture(day='2026-11-23'):
    return dict(date=day, issue_id='brief-'+day.replace('-', ''),
                title='连享会 · 快讯 | '+day.replace('-', '.'),
                status='draft', issue_type='daily', editorial_version=2,
                website_version=3, retrieved_date='2026-11-28',
                backfill=dict(prepared_date='2026-11-28',
                              reason='Synthetic authorized-scope fixture',
                              website_only=True, decision_id='D-20261128-01'),
                lianxh_posts=[], papers=[], tools=[],
                research_resources=[], conference_calls=[])


class WebsiteOnlyBackfillTests(unittest.TestCase):
    def test_only_the_two_authorized_carrier_dates_can_omit_txt(self):
        with tempfile.TemporaryDirectory() as directory:
            for day in ('2026-11-23', '2026-11-24'):
                issue=fixture(day); errors=[]
                self.assertTrue(is_website_only_backfill(issue))
                self.assertEqual(validate_wechat(issue, Path(directory), errors), [])
                self.assertEqual(errors, [])

    def test_wrong_identity_never_obtains_a_silent_txt_exemption(self):
        variants=[]
        for field,value in [('date','2026-11-22'), ('date','2026-11-28')]:
            issue=fixture(); issue[field]=value; variants.append(issue)
        for field,value in [('decision_id','D-other'), ('website_only','true'),
                            ('website_only',False), ('prepared_date','2026-11-27')]:
            issue=fixture(); issue['backfill'][field]=value; variants.append(issue)
        with tempfile.TemporaryDirectory() as directory:
            for issue in variants:
                with self.subTest(issue=issue):
                    errors=[]
                    self.assertFalse(is_website_only_backfill(issue))
                    validate_wechat(issue, Path(directory), errors)
                    self.assertTrue(errors)

    def test_ordinary_daily_still_requires_its_dated_txt(self):
        issue=fixture('2026-11-28'); issue.pop('backfill')
        with tempfile.TemporaryDirectory() as directory:
            errors=[]; folder=Path(directory)
            paths=validate_wechat(issue, folder, errors)
            self.assertEqual(paths, [folder/'2026-11-28.txt'])
            self.assertTrue(errors)

    def test_original_and_revised_old_txt_are_both_rejected_and_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            folder=Path(directory)
            for name in ('2026-11-23.txt','2026-11-23-revised.txt'):
                path=folder/name; original=b'Existing text must remain intact.'
                path.write_bytes(original); errors=[]
                validate_wechat(fixture(), folder, errors)
                self.assertTrue(errors); self.assertEqual(path.read_bytes(), original)
                path.unlink()

    def test_carrier_cutoff_and_actual_retrieval_are_both_enforced(self):
        issue=fixture()
        issue['tools']=[dict(id='synthetic-tool', release_date='2026-11-20',
                             published_date='2026-11-20',
                             retrieved_date='2026-11-28')]
        self.assertEqual(issue_date_errors(issue), [])
        for field,value in [('release_date','2026-11-24'),
                            ('published_date','2026-11-24'),
                            ('retrieved_date','2026-11-29')]:
            changed=copy.deepcopy(issue); changed['tools'][0][field]=value
            self.assertTrue(issue_date_errors(changed))
        issue['retrieved_date']='2026-11-29'
        self.assertTrue(issue_date_errors(issue))

    def test_the_narrow_mode_cannot_admit_conferences_or_results_fixes(self):
        issue=fixture(); issue['conference_calls']=[dict(id='synthetic-conference')]
        self.assertFalse(is_website_only_backfill(issue))
        issue=fixture(); issue['tools']=[dict(id='synthetic-tool',
            retrieved_date='2026-11-28', review=dict(change_type='results-fix'))]
        self.assertFalse(is_website_only_backfill(issue))

    def test_later_true_preparation_preserves_earlier_retrieval_and_verification(self):
        class FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                moment=cls(2026,11,29,12,tzinfo=timezone(timedelta(hours=8)))
                return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)
        issue=fixture(); issue['backfill']['prepared_date']='2026-11-29'
        issue['as_of']='2026-11-29T09:00:00+08:00'
        issue['tools']=[dict(id='synthetic-tool', published_date='2026-11-20',
            release_date='2026-11-20', retrieved_date='2026-11-28',
            review=dict(verified_at='2026-11-28T11:00:00+08:00'))]
        before=copy.deepcopy(issue)
        with patch('issue_dates.datetime', FrozenDatetime):
            self.assertEqual(issue_date_errors(issue), [])
            self.assertTrue(is_website_only_backfill(issue))
        self.assertEqual(issue, before)

    def test_future_preparation_is_rejected_under_a_frozen_clock(self):
        class FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                moment=cls(2026,11,29,12,tzinfo=timezone(timedelta(hours=8)))
                return moment.astimezone(tz) if tz else moment.replace(tzinfo=None)
        issue=fixture(); issue['backfill']['prepared_date']='2026-11-30'
        with patch('issue_dates.datetime', FrozenDatetime):
            self.assertTrue(issue_date_errors(issue))
            self.assertFalse(is_website_only_backfill(issue))

    def test_unknown_first_discovery_is_retained_as_unknown(self):
        issue=fixture(); issue['tools']=[dict(id='synthetic-tool',
            published_date='2026-11-20', release_date='2026-11-20',
            retrieved_date='2026-11-28', first_discovered_date='unknown')]
        before=copy.deepcopy(issue)
        self.assertEqual(issue_date_errors(issue), [])
        self.assertEqual(issue, before)


if __name__=='__main__':
    unittest.main()
