import json
import urllib.error

import pytest

from scripts.auto_qa import load_gemini_api_key, run_auto_qa


def response(text):
    return {'candidates': [{'content': {'parts': [{'text': text}]}}]}


def test_load_key_from_bom_quoted_env_file(tmp_path, monkeypatch):
    path = tmp_path / '.env'
    path.write_text('\ufeffGEMINI_API_KEY="abc123"\n', encoding='utf-8')
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    assert load_gemini_api_key(path) == 'abc123'


def test_environment_key_precedes_file(tmp_path, monkeypatch):
    path = tmp_path / '.env'
    path.write_text('GEMINI_API_KEY=file-key', encoding='utf-8')
    monkeypatch.setenv('GEMINI_API_KEY', ' env-key ')
    assert load_gemini_api_key(path) == 'env-key'


def test_missing_key_raises(tmp_path, monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    with pytest.raises(ValueError, match='缺少 GEMINI_API_KEY'):
        load_gemini_api_key(tmp_path / 'absent')


def test_passed_response_parses_fenced_json():
    result = run_auto_qa('contract', 'patch', 'tests pass', 'key',
                         http_post=lambda *_: response('```json\n{"passed":true,"summary":"全部达标","issues":[]}\n```'))
    assert result == {'passed': True, 'summary': '全部达标', 'issues': []}


def test_rejected_response_preserves_issues():
    issues = ['漏洞一', '漏洞二']
    result = run_auto_qa('contract', 'patch', 'log', 'key',
                         http_post=lambda *_: response(json.dumps({'passed': False, 'summary': '需修改', 'issues': issues})))
    assert result == {'passed': False, 'summary': '需修改', 'issues': issues}


def test_429_retries_twice_then_succeeds():
    calls, sleeps = [], []
    def post(*_):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError('url', 429, 'limited', {}, None)
        return response('{"passed":true,"summary":"好","issues":["ignored"]}')
    result = run_auto_qa('c', 'p', 'l', 'k', http_post=post, sleep_fn=sleeps.append)
    assert result['passed'] is True and result['issues'] == []
    assert len(calls) == 3 and sleeps == [15, 15]


def test_empty_patch_raises_value_error():
    with pytest.raises(ValueError):
        run_auto_qa('c', '', 'l', 'k', http_post=lambda *_: {})


def test_invalid_json_raises_runtime_error_with_cause():
    with pytest.raises(RuntimeError) as exc:
        run_auto_qa('c', 'p', 'l', 'k', http_post=lambda *_: response('not json'))
    assert exc.value.__cause__ is not None
