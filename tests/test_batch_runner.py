from pathlib import Path

from scripts.batch_runner import list_queue_cards, process_single_card


def test_queue_sorted_and_readme_ignored(tmp_path):
    for name in ('02_b.md', '01_a.md', 'README.md'):
        (tmp_path / name).write_text(name, encoding='utf-8')
    assert [p.name for p in list_queue_cards(tmp_path)] == ['01_a.md', '02_b.md']


def run_case(tmp_path, qa_results):
    card = tmp_path / 'x.md'
    card.write_text('需求', encoding='utf-8')
    done, failed = tmp_path / 'done', tmp_path / 'failed'
    calls = {'new': [], 'accept': 0, 'reset': 0}
    def new(text): calls['new'].append(text)
    def qa(*_): return qa_results.pop(0)
    ok = process_single_card(card, new, lambda: {'active_task': {'status': 'AUDIT_READY'}},
        lambda _: ('patch', 'tests pass'), qa, lambda: calls.update(accept=calls['accept'] + 1),
        lambda: calls.update(reset=calls['reset'] + 1), done, failed)
    return ok, calls, done, failed


def test_pass_once(tmp_path):
    ok, calls, done, _ = run_case(tmp_path, [{'passed': True}])
    assert ok and calls['accept'] == 1 and (done / 'x.md').exists()


def test_rework_then_pass(tmp_path):
    ok, calls, done, _ = run_case(tmp_path, [{'passed': False, 'issues': ['补充边界测试']}, {'passed': True}])
    assert ok and len(calls['new']) == 2 and '补充边界测试' in calls['new'][1]
    assert calls['accept'] == 1 and (done / 'x.md').exists()


def test_rework_fails_safely(tmp_path):
    ok, calls, _, failed = run_case(tmp_path, [{'passed': False, 'issues': ['问题']}, {'passed': False, 'issues': ['仍有问题']}])
    assert not ok and calls['reset'] >= 1 and calls['accept'] == 0 and (failed / 'x.md').exists()
