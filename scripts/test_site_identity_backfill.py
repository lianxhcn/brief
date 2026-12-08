"""Public-only identity regressions; no private operational modules are imported."""
import copy
from datetime import date,timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import validate_site_identity as validator
from issue_dates import is_website_only_backfill
from site_config import detail_url
from test_website_only_backfill import fixture as old_fixture


def current_fixture(day='2026-11-23'):
    issue=old_fixture(day)
    issue.update(retrieved_date='2026-12-09',as_of='2026-12-09T00:01:00+08:00')
    issue['backfill'].update(decision_id='D-20261209-01',prepared_date='2026-12-09')
    return issue


class SiteIdentityBackfillTests(unittest.TestCase):
    def check(self,issue,root):
        errors=[]
        with patch.object(validator,'ROOT',root):validator.check_pages_and_wechat([issue],errors)
        return errors

    def test_both_exact_authorizations_can_omit_historical_txt(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            issues=[old_fixture('2026-11-23'),old_fixture('2026-11-24')]
            issues += [current_fixture((date(2026,11,23)+timedelta(days=n)).isoformat()) for n in range(16)]
            for issue in issues:
                self.assertTrue(is_website_only_backfill(issue))
                self.assertEqual(self.check(issue,root),[],issue['date'])

    def test_ordinary_daily_still_requires_txt_and_its_exact_date_route(self):
        issue=current_fixture('2026-12-09');issue.pop('backfill')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);self.assertTrue(self.check(issue,root))
            path=root/'publish/wechat/2026-12-09.txt';path.parent.mkdir(parents=True)
            path.write_text(detail_url(issue),encoding='utf8')
            self.assertEqual(self.check(issue,root),[])
            path.write_text('https://lianxhcn.github.io/brief/issues/20261208/',encoding='utf8')
            self.assertTrue(any('当天' in error for error in self.check(issue,root)))

    def test_wrong_identity_dates_or_boolean_never_gain_exemption(self):
        variants=[]
        for day in ('2026-11-22','2026-12-09'):variants.append(current_fixture(day))
        for key,value in [('decision_id','D-other'),('website_only','true'),
                          ('website_only',False),('prepared_date','2026-12-08')]:
            issue=current_fixture();issue['backfill'][key]=value;variants.append(issue)
        variants.append(old_fixture('2026-11-25'))
        with tempfile.TemporaryDirectory() as directory:
            for issue in variants:
                self.assertFalse(is_website_only_backfill(issue))
                self.assertTrue(self.check(issue,Path(directory)))

    def test_existing_original_or_revision_txt_is_rejected_and_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);folder=root/'publish/wechat';folder.mkdir(parents=True)
            for name in ('2026-11-23.txt','2026-11-23-revised.txt'):
                path=folder/name;path.write_bytes(b'Existing original is protected.')
                self.assertTrue(any('历史微信' in error for error in self.check(current_fixture(),root)))
                self.assertEqual(path.read_bytes(),b'Existing original is protected.')
                path.unlink()

    def test_invalid_backfill_is_not_hidden_by_a_well_formed_txt(self):
        issue=current_fixture();issue['backfill']['decision_id']='D-other'
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'publish/wechat/2026-11-23.txt';path.parent.mkdir(parents=True)
            path.write_text(detail_url(issue),encoding='utf8')
            self.assertTrue(any('authorization' in error for error in self.check(issue,root)))

    def test_backfill_does_not_skip_global_old_group_file_check(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'publish/wechat/2026-09-08-general.txt';path.parent.mkdir(parents=True)
            path.write_text('Protected obsolete-group fixture',encoding='utf8')
            self.assertTrue(any('旧分群' in error for error in self.check(current_fixture(),root)))

    def test_ordinary_course_and_old_identity_checks_are_preserved(self):
        issue=current_fixture('2026-12-09');issue.pop('backfill')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);path=root/'publish/wechat/2026-12-09.txt';path.parent.mkdir(parents=True)
            path.write_text(detail_url(issue)+'\n'+validator.COURSE_URL+'\nlianxhcn/lianxh-kx',encoding='utf8')
            errors=self.check(issue,root)
            self.assertTrue(any('课程' in error for error in errors))
            self.assertTrue(any('旧公开身份' in error for error in errors))

    def test_demo_page_checks_still_execute_before_channel_exemption(self):
        issue=current_fixture();issue['status']='demo'
        with tempfile.TemporaryDirectory() as directory:
            self.assertTrue(any('DEMO' in error for error in self.check(issue,Path(directory))))


if __name__=='__main__':unittest.main()
