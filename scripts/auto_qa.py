from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable


def load_gemini_api_key(env_path: str | Path = '.env') -> str:
    key = os.environ.get('GEMINI_API_KEY', '').strip().strip('"\'').strip()
    if key:
        return key
    try:
        content = Path(env_path).read_text(encoding='utf-8-sig')
    except FileNotFoundError:
        content = ''
    for line in content.splitlines():
        name, sep, value = line.partition('=')
        if sep and name.strip() == 'GEMINI_API_KEY':
            key = value.strip().strip('"\'').strip()
            if key:
                return key
    raise ValueError('缺少 GEMINI_API_KEY')


def _http_post(url: str, payload: dict[str, Any]) -> dict[str, Any]:
    request = urllib.request.Request(url, data=json.dumps(payload).encode('utf-8'),
                                     headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(request) as response:
        return json.loads(response.read().decode('utf-8'))


def run_auto_qa(contract_text: str, patch_text: str, test_log: str, api_key: str,
                model: str = 'gemini-flash-lite-latest',
                http_post: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
                sleep_fn: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    if not contract_text or not patch_text:
        raise ValueError('contract_text 和 patch_text 不能为空')
    if not api_key:
        raise ValueError('api_key 不能为空')
    prompt = ("你是冷血、独立的代码质检官。严格对照需求冻结卡审查代码补丁和测试日志。"
              "只返回纯 JSON 对象，格式为 {\"passed\":bool,\"summary\":\"一句话中文总评\","
              "\"issues\":[\"问题\"]}。不得输出 Markdown 或其他文本。\n"
              f"需求冻结卡:\n{contract_text}\n代码补丁:\n{patch_text}\n测试日志:\n{test_log}")
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}'
    payload = {'contents': [{'parts': [{'text': prompt}]}],
               'generationConfig': {'responseMimeType': 'application/json'}}
    post = http_post or _http_post
    for attempt in range(3):
        try:
            response = post(url, payload)
            text = response['candidates'][0]['content']['parts'][0]['text'].strip()
            if text.startswith('```'):
                text = text.split('\n', 1)[-1].rsplit('```', 1)[0].strip()
            result = json.loads(text)
            if not isinstance(result, dict) or 'passed' not in result:
                raise ValueError('模型响应缺少 passed 字段')
            if not isinstance(result['passed'], bool):
                raise ValueError('passed 必须为布尔值')
            if not isinstance(result.get('summary'), str) or not isinstance(result.get('issues'), list):
                raise ValueError('模型响应字段格式无效')
            return {'passed': result['passed'], 'summary': result['summary'],
                    'issues': [] if result['passed'] else [str(issue) for issue in result['issues']]}
        except urllib.error.HTTPError as exc:
            if exc.code in {429, 500, 502, 503, 504} and attempt < 2:
                sleep_fn(15)
                continue
            raise RuntimeError('Gemini API 请求失败') from exc
        except Exception as exc:
            raise RuntimeError('Auto QA 响应处理失败') from exc
    raise RuntimeError('Gemini API 重试失败')
