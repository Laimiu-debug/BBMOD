from html import escape

import pytest

from core.gamelog import iter_rows
from core.log_evidence import extract_stacks, MAX_STACK_CHARS
from core.seedgen.error_report import redact_seed_text


def stack(text, closed=True):
    return '<div class="stacktrace-container">' + escape(text) + ('</div>' if closed else '')


def test_nested_containers_and_unfinished_eof_keep_outer_frames_once():
    html = ('<div class="stacktrace-container">outer-before'
            '<div>frame-one</div><div class="stacktrace-container">inner-frame</div>'
            '<div>outer-after</div><br>unfinished-frame')
    result = extract_stacks(html, redact_seed_text)
    for frame in ('outer-before', 'frame-one', 'inner-frame', 'outer-after', 'unfinished-frame'):
        assert result.count(frame) == 1
    assert iter_rows(html) == []  # Stack evidence never becomes gameplay result rows.


def test_unfinished_ninth_stack_obeys_latest_eight_block_limit():
    html = ''.join(stack(f'frame-{i}') for i in range(8)) + stack('frame-8', closed=False)
    result = extract_stacks(html, redact_seed_text)
    assert 'frame-0' not in result
    assert all(f'frame-{i}' in result for i in range(1, 9))


@pytest.mark.parametrize('secret', [
    'token="' + 'QUOTED_SECRET ' * 1200 + '"',
    'api_key="' + 'QUOTED_SECRET ' * 1200,
    '-----BEGIN RSA PRIVATE KEY-----\n' + 'PRIVATE_SECRET\n' * 1200 + '-----END RSA PRIVATE KEY-----',
    '-----BEGIN PRIVATE KEY-----\n' + 'PRIVATE_SECRET\n' * 1200,
])
def test_secret_redaction_precedes_per_block_and_total_truncation(secret):
    html = stack('older frame\n' * 1000) + stack('credential frame\n' + secret)
    html += stack('newest-frame scripts/example.nut:42')
    result = extract_stacks(html, redact_seed_text)
    assert 'QUOTED_SECRET' not in result and 'PRIVATE_SECRET' not in result
    assert 'newest-frame scripts/example.nut:42' in result
    assert '已隐藏' in result and len(result) <= MAX_STACK_CHARS


def test_paths_contacts_bearer_and_attributes_are_not_exposed():
    html = stack('frame scripts/example.nut:9\n'
                 'token="ENTITY_SECRET"\nBearer BEARER_SECRET\n'
                 'C:\\Users\\ExamplePerson\\log.html\n'
                 'person@example.test 192.168.0.9\n')
    result = extract_stacks(html, redact_seed_text)
    assert 'frame scripts/example.nut:9' in result
    for private in ('ENTITY_SECRET', 'BEARER_SECRET', 'ExamplePerson', 'person@example.test', '192.168.0.9'):
        assert private not in result


@pytest.mark.parametrize('credential', [
    'Cookie: session=SECRET_A; csrftoken=SECRET_B',
    'Authorization: Custom SECRET_A SECRET_B',
    r'password="abc\"SECRET_A SECRET_B"',
    r"token='abc\'SECRET_A SECRET_B'",
    'password="abc SECRET_A SECRET_B' + '\\',
])
def test_composite_headers_and_escaped_or_unfinished_quoted_values(credential):
    result = extract_stacks(stack('frame-before\n' + credential + '\n') + stack('frame-after'), redact_seed_text)
    assert 'SECRET_A' not in result and 'SECRET_B' not in result
    assert 'frame-before' in result and 'frame-after' in result


def test_stack_budget_retains_latest_evidence_and_marks_omissions():
    html = ''.join(stack(f'frame-{i}\n' + 'x' * 9000) for i in range(10))
    result = extract_stacks(html, redact_seed_text)
    assert len(result) <= MAX_STACK_CHARS
    assert 'frame-9' in result and 'frame-0' not in result
    assert '较早的堆栈内容已省略' in result and '该堆栈后续已省略' in result


@pytest.mark.parametrize('html', ['', '<div class="stacktrace-container"><br></div>',
    '<div class="row critical"><div class="text">Script Stacktrace:</div></div>'])
def test_missing_or_empty_containers_do_not_invent_frames(html):
    assert extract_stacks(html, redact_seed_text) == ''
