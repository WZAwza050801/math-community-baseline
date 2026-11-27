"""Rehearse recovery and an old code version using disposable synthetic data only."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from ops.recovery_rehearsal import _backup, _digest, _login, _settings
from site_app.main import create_app

OLD_REVISION = 'f11716c'
BASELINE = Path(__file__).resolve().parents[2] / 'community-local-baseline'
PNG = Path(__file__).resolve().parents[1] / 'site_app' / 'demo_attachments' / 'synthetic-plot.png'

OLD_CHECK = r'''
import json, sys
from pathlib import Path
from fastapi.testclient import TestClient
from site_app.config import Settings
from site_app.main import create_app
import site_app

db, image_id, decision_id = sys.argv[1:]
settings = Settings(env='test', db_path=Path(db), demo_fixtures=False,
                    session_secret='synthetic-rollback-only', public_origin='http://127.0.0.1:8000')
with TestClient(create_app(settings)) as client:
    login = client.post('/api/v1/auth/login', json={'email':'qiao.bei@outside.example','password':'fixture-password'})
    login.raise_for_status()
    reputation = client.get('/api/v1/me/reputation', headers={'Authorization':'Bearer '+login.json()['token']})
    reputation.raise_for_status()
    entry = next(item for item in reputation.json()['entries'] if item['decisionId'] == decision_id)
    page = client.get('/account/reputation')
    page.raise_for_status()
    image = client.get('/api/v1/attachments/'+image_id+'/content')
    problem = client.get('/api/v1/problems/Q-A')
    problem.raise_for_status()
    print(json.dumps({'old_module':site_app.__file__, 'image_hidden':image.status_code == 404,
                      'net_points':reputation.json()['netPoints'], 'original_points':entry['pointsDelta'],
                      'effective_field_missing':'effectivePointsDelta' not in entry,
                      'page_omits_adjusted_value':'复核后本条分值' not in page.text,
                      'page_displays_original':'分值 -3' in page.text,
                      'problem_status':problem.json()['overallStatus']}))
'''


def _checked(response):
    response.raise_for_status()
    return response.json()


def _old_version(root: Path, restored: Path, image_id: str, decision_id: str) -> dict:
    checkout = root / 'old-code'
    checkout.mkdir()
    archive = root / 'old-code.tar'
    revision = subprocess.run(['git', 'rev-parse', f'{OLD_REVISION}^{{commit}}'], cwd=BASELINE,
                              capture_output=True, text=True, check=True).stdout.strip()
    with archive.open('wb') as output:
        subprocess.run(['git', 'archive', '--format=tar', revision, 'community-web/site_app'],
                       cwd=BASELINE, stdout=output, check=True)
    with tarfile.open(archive, 'r') as bundle:
        bundle.extractall(path=checkout, filter='data')
    old_web = checkout / 'community-web'
    environment = dict(os.environ)
    environment.pop('PYTHONPATH', None)
    environment['PYTHONUTF8'] = '1'
    completed = subprocess.run([sys.executable, '-c', OLD_CHECK, str(restored), image_id, decision_id],
        cwd=old_web, env=environment, capture_output=True, text=True, encoding='utf-8', check=True, timeout=60)
    result = json.loads(completed.stdout)
    if not Path(result['old_module']).resolve().is_relative_to(old_web.resolve()):
        raise RuntimeError('old version was not loaded from the disposable checkout')
    result['revision'] = revision
    return result


def _run(root: Path) -> dict:
    if not root.is_dir() or any(root.iterdir()):
        raise ValueError('rehearsal directory must be empty')
    start = time.monotonic()
    live, snapshot, restored = (root / name for name in ('live.sqlite', 'snapshot.sqlite', 'restored.sqlite'))
    with TestClient(create_app(_settings(live, True))) as source:
        reporter = _login(source, 'lin.an@campus.example')
        subject = _login(source, 'qiao.bei@outside.example')
        decider = _login(source, 's1@campus.example')
        reviewer = _login(source, 's2@campus.example')
        report = _checked(source.post('/api/v1/reports', headers=reporter, json={
            'topicId': 102, 'postNumber': 2, 'ruleCode': 'abuse', 'note': '合成恢复演练', 'intentId': 'rollback-report-01'}))
        decision = _checked(source.post('/api/v1/staff/decisions', headers=decider, json={
            'reportId': report['reportId'], 'action': 'uphold', 'pointsDelta': -3, 'reason': '合成扣分',
            'expectedVersion': 1, 'intentId': 'rollback-decision-01'}))
        appeal = _checked(source.post('/api/v1/me/appeals', headers=subject,
            json={'decisionId': decision['decisionId'], 'reason': '合成申诉'}))
        _checked(source.post(f"/api/v1/staff/appeals/{appeal['appealId']}/decisions", headers=reviewer, json={
            'outcome': 'adjust', 'adjustedPointsDelta': -1, 'reason': '合成复核', 'expectedVersion': 1,
            'intentId': 'rollback-adjust-01'}))
        image = _checked(source.post('/api/v1/me/attachment-drafts/rollback-image-stage',
            headers={**reporter, 'Content-Type': 'image/png'}, content=PNG.read_bytes()))['attachmentId']
        posted = _checked(source.post('/api/v1/discussions/102/replies', headers=reporter, json={
            'sourceMarkdown': '合成恢复图片回复', 'attachmentIds': [image], 'intentId': 'rollback-image-reply'}))
        number = posted['postNumber']
        image_url = f'/api/v1/attachments/{image}/content'
        initial_image = source.get(image_url)
        if initial_image.status_code != 200:
            raise RuntimeError('synthetic image was not public before the snapshot')
        initial_image_hash = hashlib.sha256(initial_image.content).hexdigest()
        _backup(live, snapshot)
        snapshot_hash = _digest(snapshot)
        later = _checked(source.post('/api/v1/discussions/102/replies', headers=reporter,
            json={'sourceMarkdown': '快照后合成回复', 'intentId': 'rollback-later-reply'}))['postNumber']
        later_visible = _checked(source.get('/api/v1/discussions/102', params={'postNumber': later}))['targetState'] == 'visible'
        # Simulate a forum withdrawal on the isolated source; it happened after the backup.
        with sqlite3.connect(live) as conn:
            changed = conn.execute("UPDATE posts SET state='withdrawn' WHERE topic_id=102 AND post_number=?", (number,)).rowcount
            if changed != 1:
                raise RuntimeError('synthetic source post was not found')
        source_image_hidden = source.get(image_url).status_code == 404
        if not source_image_hidden:
            raise RuntimeError('synthetic source withdrawal did not take effect')
        _backup(snapshot, restored)
        hashes_match = snapshot_hash == _digest(restored)
        with sqlite3.connect(restored) as conn:
            integrity = conn.execute('PRAGMA integrity_check').fetchone()[0]
        with TestClient(create_app(_settings(restored, False))) as target:
            restored_image = target.get(image_url)
            snapshot_image_visible = restored_image.status_code == 200
            image_hash_matches = hashlib.sha256(restored_image.content).hexdigest() == initial_image_hash
            absent = _checked(target.get('/api/v1/discussions/102', params={'postNumber': later}))['targetState'] == 'missing'
            problem_status = _checked(target.get('/api/v1/problems/Q-A'))['overallStatus']
            source_problem = _checked(target.get('/api/v1/sources/source-01'))['problemUid']
            restored_user = _login(target, 'qiao.bei@outside.example')
            reputation = _checked(target.get('/api/v1/me/reputation', headers=restored_user))
            entry = next(item for item in reputation['entries'] if item['decisionId'] == decision['decisionId'])
            # A restore must not be served until post-snapshot withdrawals are reconciled.
            with sqlite3.connect(live) as live_conn, sqlite3.connect(restored) as restored_conn:
                current_state = live_conn.execute('SELECT state FROM posts WHERE topic_id=102 AND post_number=?', (number,)).fetchone()
                if current_state != ('withdrawn',):
                    raise RuntimeError('cannot reconcile synthetic withdrawal')
                changed = restored_conn.execute("UPDATE posts SET state='withdrawn' WHERE topic_id=102 AND post_number=? AND state='published'", (number,)).rowcount
                if changed != 1:
                    raise RuntimeError('synthetic restore differs from expected snapshot')
            reconciled_hidden = target.get(image_url).status_code == 404
    older = _old_version(root, restored, image, decision['decisionId'])
    return {
        'snapshot_sha256': snapshot_hash, 'snapshot_hash_matches_restored': hashes_match,
        'snapshot_integrity': integrity, 'problem_status': problem_status,
        'snapshot_image_visible': snapshot_image_visible, 'image_hash_matches': image_hash_matches,
        'source_image_hidden_after_snapshot': source_image_hidden, 'source_later_reply_visible': later_visible,
        'snapshot_loses_later_reply': absent,
        'snapshot_would_reexpose_withdrawn_image': source_image_hidden and snapshot_image_visible,
        'restored_source_problem': source_problem,
        'reconciled_image_hidden': reconciled_hidden, 'older_version_image_hidden': older['image_hidden'],
        'current_net_points': reputation['netPoints'], 'older_version_net_points': older['net_points'],
        'current_original_points': entry['pointsDelta'], 'older_version_original_points': older['original_points'],
        'current_effective_points': entry['effectivePointsDelta'],
        'older_version_effective_field_missing': older['effective_field_missing'],
        'older_version_page_omits_adjusted_value': older['page_omits_adjusted_value'],
        'older_version_page_displays_original': older['page_displays_original'],
        'rollback_ready': not older['effective_field_missing'] and older['image_hidden'],
        'older_code_revision': older['revision'], 'older_problem_status': older['problem_status'],
        'elapsed_seconds': round(time.monotonic() - start, 3), 'scope': 'disposable synthetic SQLite only',
    }


def run_rehearsal() -> dict:
    with tempfile.TemporaryDirectory(prefix='community-synthetic-rollback-') as directory:
        environment = {**os.environ, 'PYTHONUTF8': '1'}
        completed = subprocess.run([sys.executable, '-m', 'ops.rollback_rehearsal', '--internal-worker', directory],
                                   capture_output=True, text=True, encoding='utf-8', errors='replace',
                                   env=environment, check=True, timeout=120)
        return json.loads(completed.stdout)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--internal-worker':
        worker_root = Path(sys.argv[2]).resolve()
        if worker_root.parent != Path(tempfile.gettempdir()).resolve() or not worker_root.name.startswith('community-synthetic-rollback-'):
            raise SystemExit('invalid temporary directory')
        print(json.dumps(_run(worker_root), ensure_ascii=False))
    elif len(sys.argv) == 1:
        print(json.dumps(run_rehearsal(), ensure_ascii=False, indent=2))
    else:
        raise SystemExit('no arguments are supported')
