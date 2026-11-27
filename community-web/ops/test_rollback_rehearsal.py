from ops.rollback_rehearsal import run_rehearsal


def test_synthetic_recovery_reconciles_withdrawal_and_detects_old_version_mismatch():
    result = run_rehearsal()
    assert result['snapshot_integrity'] == 'ok'
    assert result['snapshot_hash_matches_restored']
    assert result['problem_status'] == 'pending_verification'
    assert result['snapshot_image_visible']
    assert result['image_hash_matches']
    assert result['source_image_hidden_after_snapshot']
    assert result['source_later_reply_visible']
    assert result['snapshot_loses_later_reply']
    assert result['snapshot_would_reexpose_withdrawn_image']
    assert result['reconciled_image_hidden']
    assert result['older_version_image_hidden']
    assert result['older_version_net_points'] == result['current_net_points'] == 9
    assert result['current_original_points'] == result['older_version_original_points'] == -3
    assert result['current_effective_points'] == -1
    assert result['older_version_effective_field_missing']
    assert result['older_version_page_omits_adjusted_value']
    assert result['older_version_page_displays_original']
    assert result['restored_source_problem'] == 'Q-A'
    assert result['older_problem_status'] == 'pending_verification'
    assert result['rollback_ready'] is False
    assert result['older_code_revision'].startswith('f11716c')
    assert result['elapsed_seconds'] >= 0
