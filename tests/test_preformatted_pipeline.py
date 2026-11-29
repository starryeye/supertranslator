"""Real public preformatted consumers: no translation service or checker doubles."""

import hashlib
import json
import os
from pathlib import Path

from bs4 import BeautifulSoup
import pytest

import supertranslator.cli as cli
from supertranslator.models import read_segments
from supertranslator.preformatted_contract import canonical_bytes, canonical_sha256
from tests.web_review_fixtures import approve_web_run


SOURCE = (b'<!doctype html><html><head><meta charset="utf-8"></head><body>'
          b'<pre id="manual">Read <a id="guide" href="#manual">the guide</a>. See https://exam\r\n'
          b'ple.test/a?x=1&amp;y=2 today.\r\n'
          b'+---+\r\n| A |</pre><pre id="code"><code>A\r\nB</code></pre></body></html>')
DIMENSIONS = ('semantic_fidelity', 'qualification_preservation', 'naturalness',
              'terminology', 'boundary_consistency', 'protected_content')


def _run(tmp_path):
    run = tmp_path / '작업 공간' / '.supertranslator/runs/검토 run'
    output = tmp_path / '작업 공간' / 'translated-pages/검토 run'
    run.mkdir(parents=True)
    output.parent.mkdir(parents=True)
    (run / 'assets').mkdir()
    (run / 'source.html').write_bytes(SOURCE)
    (run / 'assets/theme.css').write_bytes(b'body { margin: 8px; }')
    capture = {'requested_url': 'https://example.com/', 'final_url': 'https://example.com/',
               'captured_at': '2026-10-17T00:00:00Z',
               'asset_map': {'https://example.com/theme.css': 'assets/theme.css'},
               'critical_assets': ['assets/theme.css'], 'optional_assets': [],
               'missing_optional_assets': [],
               'fingerprints': {name: hashlib.sha256((run / name).read_bytes()).hexdigest()
                                for name in ('source.html', 'assets/theme.css')}}
    (run / 'capture.json').write_bytes(canonical_bytes(capture))
    return run, output


def _command(command, run, output=None):
    args = [command, '--run-dir', str(run)]
    if output is not None:
        args += ['--output-dir', str(output)]
    return cli.main(args)


def _review_classification(run):
    analysis = json.loads((run / 'preformatted/analysis.json').read_bytes())
    packages = {p.stem: canonical_sha256(json.loads(p.read_bytes()))
                for p in (run / 'preformatted/packages').glob('*.json')}
    review = {'schema_version': '1.0', 'source_sha256': analysis['source_sha256'],
              'analysis_sha256': canonical_sha256(analysis), 'package_sha256': packages,
              'blocks': [
                  {'id': 'block-000001', 'pre_id': 'pre-000001',
                   'line_ids': ['line-000001', 'line-000002'], 'role': 'prose', 'evidence': 'Read',
                   'metadata': {}, 'literal_spans': [{
                       'kind': 'url', 'start_line_id': 'line-000001', 'start_column': 20,
                       'end_line_id': 'line-000002', 'end_column': 18,
                       'source_sha256': hashlib.sha256(b'https://exam\r\nple.test/a?x=1&y=2').hexdigest()}]},
                  {'id': 'block-000002', 'pre_id': 'pre-000001',
                   'line_ids': ['line-000003', 'line-000004'], 'role': 'literal-table',
                   'evidence': '+---+', 'metadata': {}, 'literal_spans': []}],
              'unresolved_required': []}
    # Deliberately pretty: the file digest and canonical review digest differ.
    (run / 'preformatted/review.json').write_text(json.dumps(review, indent=2) + '\n', encoding='utf-8')


def _assembled(tmp_path):
    run, output = _approved_run(tmp_path)
    assert _command('assemble', run, output) == 0
    return run, output


def _approved_run(tmp_path, source=None):
    run, output = _run(tmp_path) if source is None else _generic_run(tmp_path, source)
    assert _command('prepare-preformatted', run) == 0
    _review_classification(run)
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0
    assert _command('plan-zones', run) == 0
    (run / 'glossary.json').write_text('{}\n', encoding='utf-8')
    (run / 'document-summary.txt').write_text('Manual prose with a protected guide link, wrapped URL, fixed grid and code.\n', encoding='utf-8')
    assert _command('prepare-assignments', run) == 0
    segments = [s for s in read_segments(run / 'segments.jsonl') if s.target]
    assert len(segments) == 1
    # These are authored fixture translations; tokens are immutable inline locations.
    text = segments[0].source_text.replace('Read ', '읽기: ').replace('the guide', '안내서')
    assert '읽기: ' in text
    (run / 'translations').mkdir()
    (run / 'translations/zone-001.jsonl').write_text(json.dumps({
        'segment_id': segments[0].id, 'text': text, 'notes': None,
        'glossary_observations': {}}, ensure_ascii=False) + '\n', encoding='utf-8')
    (run / 'review.json').write_text(json.dumps({
        'unresolved_required': [], 'retries': {'zone-001': 0},
        'section_findings': {'zone-001': [
            {'dimension': name, 'verdict': 'pass',
             'evidence': f'Fixture reviewer compared source and Korean {name}.'}
            for name in DIMENSIONS]}}) + '\n', encoding='utf-8')
    assert _command('validate-translations', run) == 0
    approve_web_run(run)
    return run, output


def _no_pass(output):
    manifest = output / 'manifest.json'
    report = output / 'review-report.md'
    assert not manifest.exists() or json.loads(manifest.read_bytes())['qa_status'] != 'passed'
    assert not report.exists() or '**PASS**' not in report.read_text(encoding='utf-8')


def _compatible_file_snapshot(path):
    """Use the existing read primitive compatible with retained native handles."""
    import supertranslator.pdf_assemble as storage
    root = storage._open_directory_anchor(path.parent, 'test replacement snapshot')
    opened = None
    try:
        opened = storage._open_anchored_input_file(root, path.name, 'test replacement evidence')
        payload = opened.stream.read()
        storage._verify_anchored_evidence(root, {path.name: opened})
        return opened.identity, payload
    finally:
        storage._close_opened_file(opened)
        root.close()


def _attempt_held_replacement(foreign, target, observed=None):
    """Observe the actual native attack, without releasing any production handle."""
    if observed is None:
        observed = {}
    observed.update({'target': target, 'foreign': foreign, 'completed': False, 'attempted': False})
    observed['original_identity'], observed['original_bytes'] = _compatible_file_snapshot(target)
    observed['foreign_identity'], observed['foreign_bytes'] = _compatible_file_snapshot(foreign)
    assert observed['foreign_identity'] != observed['original_identity']
    observed['attempted'] = True
    try:
        foreign.replace(target)
    except PermissionError as error:
        if os.name != 'nt' or error.winerror not in {5, 32}:
            raise
        observed['blocked'] = error
        assert _compatible_file_snapshot(target) == (observed['original_identity'], observed['original_bytes'])
        _assert_foreign_replacement_survives(observed)
        print(f'held replacement blocked by native Windows error {error.winerror}')
    else:
        observed['completed'] = True
        _assert_foreign_replacement_survives(observed)
        print('held replacement completed; exact foreign identity recorded')
    return observed


def _assert_foreign_replacement_survives(observed):
    assert observed['attempted']
    path = observed['target'] if observed['completed'] else observed['foreign']
    assert _compatible_file_snapshot(path) == (observed['foreign_identity'], observed['foreign_bytes'])


def _generic_run(tmp_path, source):
    """Fresh captures only; existing snapshots and their expected outputs stay frozen."""
    run, output = _run(tmp_path)
    (run / 'source.html').write_bytes(source)
    capture = json.loads((run / 'capture.json').read_bytes())
    capture['fingerprints']['source.html'] = hashlib.sha256(source).hexdigest()
    (run / 'capture.json').write_bytes(canonical_bytes(capture))
    return run, output


def _generic_review(run, blocks):
    analysis = json.loads((run / 'preformatted/analysis.json').read_bytes())
    payload = {
        'schema_version': '1.0', 'source_sha256': analysis['source_sha256'],
        'analysis_sha256': canonical_sha256(analysis),
        'package_sha256': {p.stem: canonical_sha256(json.loads(p.read_bytes()))
                           for p in (run / 'preformatted/packages').glob('*.json')},
        'blocks': blocks, 'unresolved_required': [],
    }
    (run / 'preformatted/review.json').write_bytes(canonical_bytes(payload))
    return payload


def _block(number, pre, lines, role, evidence, metadata=None, spans=None):
    return {'id': f'block-{number:06d}', 'pre_id': f'pre-{pre:06d}',
            'line_ids': [f'line-{n:06d}' for n in lines], 'role': role,
            'evidence': evidence, 'metadata': metadata or {}, 'literal_spans': spans or []}


def test_id_bearing_attribute_targets_complete_reviewed_web_pipeline(tmp_path):
    # A capture-shaped fixture must survive the real extractor and browser QA.
    source = (b'<!doctype html><html><head><meta charset="utf-8"></head><body>'
              b'<pre id="article">Reviewed summary.</pre>'
              b'<input id="query" type="text" aria-label="Search documents" '
              b'placeholder="Find a document" data-ajax-url="/lookup">'
              b'<a id="manual" href="/manual" title="Read manual">Open manual</a>'
              b'</body></html>')
    run, output = _generic_run(tmp_path, source)
    assert _command('prepare-preformatted', run) == 0
    _generic_review(run, [_block(1, 1, [1], 'prose', 'Reviewed summary.')])
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0
    assert (run / 'source.html').read_bytes() == source
    marked = BeautifulSoup((run / 'preformatted-source.html').read_bytes(), 'html.parser')
    assert marked.find(id='query')['data-wt-segment']
    assert marked.find(id='manual')['data-wt-segment']
    assert marked.find(id='query')['data-ajax-url'] == '/lookup'
    assert marked.find(id='manual')['href'] == '/manual'
    from supertranslator.preformatted_runtime import hold_processing_source, verify_preformatted_output
    marked_copy = tmp_path / 'held-marked-copy.html'
    marked_bytes = (run / 'preformatted-source.html').read_bytes()
    marked_copy.write_bytes(marked_bytes)
    with hold_processing_source(run, phase='assemble') as held:
        verify_preformatted_output(held, marked_copy)
        marked_copy.write_bytes(marked_bytes.replace(
            marked.find(id='query')['data-wt-segment'].encode(), b'seg-999999', 1))
        with pytest.raises(ValueError):
            verify_preformatted_output(held, marked_copy)
    assert _command('plan-zones', run) == 0
    (run / 'glossary.json').write_text('{}\n', encoding='utf-8')
    (run / 'document-summary.txt').write_text('Reviewed summary and search controls.\n', encoding='utf-8')
    assert _command('prepare-assignments', run) == 0
    segments = [segment for segment in read_segments(run / 'segments.jsonl') if segment.target]
    assert any('Search documents' in segment.source_text for segment in segments)
    assert any('Read manual' in segment.source_text for segment in segments)
    translations = [segment.source_text.replace('Reviewed summary.', '검토한 요약입니다.')
                    .replace('Search documents', '문서 검색')
                    .replace('Find a document', '문서 찾기')
                    .replace('Read manual', '설명서 읽기')
                    .replace('Open manual', '설명서 열기') for segment in segments]
    assert any('문서 검색' in text for text in translations)
    (run / 'translations').mkdir()
    (run / 'translations/zone-001.jsonl').write_text(''.join(json.dumps({
        'segment_id': segment.id, 'text': translated, 'notes': None,
        'glossary_observations': {},
    }, ensure_ascii=False) + '\n' for segment, translated in zip(segments, translations, strict=True)),
        encoding='utf-8')
    (run / 'review.json').write_text(json.dumps({
        'unresolved_required': [], 'retries': {'zone-001': 0},
        'section_findings': {'zone-001': [
            {'dimension': name, 'verdict': 'pass',
             'evidence': 'Authored fixture review of source and Korean target.'}
            for name in DIMENSIONS]},
    }), encoding='utf-8')
    assert _command('validate-translations', run) == 0
    approve_web_run(run)
    assert _command('assemble', run, output) == 0
    assert _command('qa', run, output) == 0
    final = BeautifulSoup((output / 'index.html').read_bytes(), 'html.parser')
    assert final.find(id='query')['aria-label'] == '문서 검색'
    assert final.find(id='query')['placeholder'] == '문서 찾기'
    assert final.find(id='query')['data-ajax-url'] == '/lookup'
    assert final.find(id='manual')['title'] == '설명서 읽기'
    assert final.find(id='manual')['href'] == '/manual'
    assert not final.select('[data-wt-segment]')


def _inventory_before_state_appears(monkeypatch, module, run, tmp_path):
    """Actually remove every state indicator for the released inventory."""
    real = module._has_preformatted_state
    observed = []

    def transition(path):
        if observed:
            return real(path)
        moved = []
        for source in [run / 'preformatted', run / 'preformatted-source.html',
                       *sorted((run / 'assets').glob('wt-preformatted-*'))]:
            saved = tmp_path / ('saved-' + source.name)
            source.rename(saved)
            moved.append((source, saved))
        try:
            absent = real(path)
            assert absent is False
        finally:
            for source, saved in moved:
                saved.rename(source)
        assert real(path) is True
        observed.append(absent)
        return absent

    monkeypatch.setattr(module, '_has_preformatted_state', transition)
    return observed


@pytest.mark.parametrize('late_change', ['source', 'output', 'foreign-report'])
def test_qa_inventory_to_selected_source_race_never_leaves_owned_pass(
    tmp_path, monkeypatch, late_change
):
    # The legacy route must not publish a normalized PASS without a transaction.
    run, output = _assembled(tmp_path)
    prior = {'manifest.json': b'{"qa_status":"passed","old":true}\n',
             'review-report.md': b'# Exact old report\n**PASS**\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    foreign = output / 'foreign-note.md'
    foreign.write_bytes(b'Foreign survivor\n')
    observed = _inventory_before_state_appears(monkeypatch, cli, run, tmp_path)
    real_publish = cli._publish_qa_evidence
    replacements = []
    publications = []

    def publish_then_change(*args, **kwargs):
        publications.append(True)
        real_publish(*args, **kwargs)
        if late_change == 'foreign-report':
            replacements.append(_attempt_held_replacement(
                foreign, output / 'review-report.md'))
            raise ValueError('stop acceptance after attempted foreign replacement')
        path = run / 'source.html' if late_change == 'source' else output / 'index.html'
        path.write_bytes(path.read_bytes() + b'\n')

    monkeypatch.setattr(cli, '_publish_qa_evidence', publish_then_change)
    assert _command('qa', run, output) != 0
    assert observed == [False]
    assert publications == []
    _no_pass(output)
    for name, payload in prior.items():
        assert any(p.read_bytes() == payload
                   for p in output.glob('.qa-evidence-*/prior-' + name))
    if replacements:
        _assert_foreign_replacement_survives(replacements[0])
    else:
        assert foreign.read_bytes() == b'Foreign survivor\n'


@pytest.mark.parametrize('source_name', ['source.html', 'preformatted-source.html'])
def test_direct_qa_absent_inventory_cannot_bypass_new_state(
    tmp_path, monkeypatch, source_name
):
    from supertranslator.models import QAInputs, MasterReview
    import supertranslator.qa as qa
    run, output = _assembled(tmp_path)
    observed = _inventory_before_state_appears(monkeypatch, qa, run, tmp_path)
    result = qa.run_qa(QAInputs(
        run / source_name, output / 'index.html', 'https://example.com/',
        {'s'}, {'s'}, [], [], run / 'qa-screenshots', MasterReview([], {}, {})))
    assert observed == [False]
    assert not result.passed
    assert 'preformatted-provenance' in {f.code for f in result.required_findings}
    assert result.screenshots == []


def test_qa_inventory_to_invalid_state_quarantines_prior_pass(tmp_path, monkeypatch):
    # Selection can fail before yielding the normalized source; prior PASS is still stale.
    run, output = _assembled(tmp_path)
    prior = {'manifest.json': b'{"qa_status":"passed","old":true}\n',
             'review-report.md': b'# Exact old report\n**PASS**\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    survivor = output / 'foreign-note.md'
    survivor.write_bytes(b'Foreign survivor\n')
    observed = _inventory_before_state_appears(monkeypatch, cli, run, tmp_path)
    transition = cli._has_preformatted_state

    def transition_then_corrupt(path):
        absent = transition(path)
        if not absent:
            (run / 'preformatted/provenance.json').unlink()
        return absent

    monkeypatch.setattr(cli, '_has_preformatted_state', transition_then_corrupt)
    assert _command('qa', run, output) != 0
    assert observed == [False]
    _no_pass(output)
    for name, payload in prior.items():
        assert any(p.read_bytes() == payload
                   for p in output.glob('.qa-evidence-*/prior-' + name))
    assert survivor.read_bytes() == b'Foreign survivor\n'


@pytest.mark.parametrize('field', [
    'kind', 'start_line_id', 'end_line_id', 'start_column', 'end_column', 'source_sha256'])
@pytest.mark.parametrize('bad_value', [{}, []])
def test_materialize_malformed_literal_span_scalars_return_one_status(
    tmp_path, capsys, field, bad_value
):
    # Non-string kind must never leak an unhashable mapping TypeError.
    run, _ = _run(tmp_path)
    assert _command('prepare-preformatted', run) == 0
    _review_classification(run)
    path = run / 'preformatted/review.json'
    payload = json.loads(path.read_bytes())
    payload['blocks'][0]['literal_spans'][0][field] = bad_value
    path.write_bytes(canonical_bytes(payload))
    capsys.readouterr()
    assert _command('materialize-preformatted', run) == 4
    captured = capsys.readouterr()
    assert [json.loads(line) for line in captured.out.splitlines()] == [
        {'command': 'materialize-preformatted', 'exit_code': 4, 'status': 'error'}]
    assert not (run / 'preformatted-source.html').exists()
    assert not (run / 'preformatted/provenance.json').exists()
    assert not list((run / 'assets').glob('wt-preformatted-*'))


@pytest.mark.parametrize('inline', [False, True, 'anchor'])
def test_reviewed_code_reaches_real_consumers_without_translating_code(tmp_path, inline):
    # Markup-only semantic classification and mixed-line rejection both lose valid prose.
    if inline:
        middle = ('<a id="reader" href="#notes"><code class="api" title="Exact API">'
                  'open(path)</code></a>' if inline == 'anchor' else '<code>open(path)</code>')
        body = f'Call {middle} to read the file.'
        blocks = [_block(1, 1, [1], 'prose', 'Call')]
        expected = ['Call ⟦WT:000000⟧ to read the file.']
        if inline == 'anchor':
            expected = ['Call ⟦WT:000000⟧⟦WT:000001⟧⟦WT:000002⟧ to read the file.']
    else:
        body = 'Run the command below.\n  printf  "hello"  \nThen inspect the output.'
        blocks = [_block(1, 1, [1], 'prose', 'Run the command below.'),
                  _block(2, 1, [2], 'literal-code', 'printf  "hello"'),
                  _block(3, 1, [3], 'prose', 'Then inspect the output.')]
        expected = ['Run the command below.\n', 'Then inspect the output.']
    source = ('<!doctype html><html><head><meta charset="utf-8"></head><body>'
              f'<pre id="notes">{body}</pre></body></html>').encode()
    run, output = _generic_run(tmp_path, source)
    assert _command('prepare-preformatted', run) == 0
    _generic_review(run, blocks)
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0
    segments = [s for s in read_segments(run / 'segments.jsonl') if s.target]
    assert [s.source_text for s in segments] == expected
    assert _command('plan-zones', run) == 0
    (run / 'glossary.json').write_text('{}\n', encoding='utf-8')
    (run / 'document-summary.txt').write_text('Read the file or inspect the command output.\n', encoding='utf-8')
    assert _command('prepare-assignments', run) == 0
    (run / 'translations').mkdir()
    translated = [s.source_text.replace('Call ', '호출: ').replace(' to read the file.', ' 파일을 읽습니다.')
                  .replace('Run the command below.', '아래 명령을 실행합니다.')
                  .replace('Then inspect the output.', '그런 다음 출력을 확인합니다.') for s in segments]
    (run / 'translations/zone-001.jsonl').write_text(''.join(json.dumps({
        'segment_id': s.id, 'text': text, 'notes': None, 'glossary_observations': {}
    }, ensure_ascii=False) + '\n' for s, text in zip(segments, translated, strict=True)), encoding='utf-8')
    (run / 'review.json').write_text(json.dumps({
        'unresolved_required': [], 'retries': {'zone-001': 0},
        'section_findings': {'zone-001': [
            {'dimension': name, 'verdict': 'pass', 'evidence': 'Authored fixture review: prose translated, code exact.'}
            for name in DIMENSIONS]}}), encoding='utf-8')
    assert _command('validate-translations', run) == 0
    approve_web_run(run)
    assert _command('assemble', run, output) == 0
    assert _command('qa', run, output) == 0
    soup = BeautifulSoup((output / 'index.html').read_bytes().decode('utf-8'), 'html.parser')
    if inline:
        assert soup.code.get_text() == 'open(path)'
        assert '호출: ' in soup.get_text() and '파일을 읽습니다.' in soup.get_text()
        if inline == 'anchor':
            assert soup.code.attrs == {'class': ['api'], 'title': 'Exact API'}
            assert soup.find(id='reader')['href'] == '#notes'
        analysis = json.loads((run / 'preformatted/analysis.json').read_bytes())
        evidence = json.loads((run / 'preformatted/provenance.json').read_bytes())['evidence']
        assert evidence['constraints'][0]['path'] == analysis['constraints'][0]['path']
    else:
        assert soup.select_one('[data-wt-preformatted-literal]').get_text() == '  printf  "hello"  \n'
        assert '아래 명령을 실행합니다.' in soup.get_text()
        assert '그런 다음 출력을 확인합니다.' in soup.get_text()
    assert (run / 'source.html').read_bytes() == source
    assert json.loads((output / 'manifest.json').read_bytes())['qa_status'] == 'passed'
    assert len(list((run / 'qa-screenshots').glob('*.png'))) == 2


def test_generic_code_only_preparation_is_exact_noop(tmp_path):
    # Reclassifying explicit code or publishing unnecessary state breaks this.
    source = b'<html><body><p>Compile the sample.</p><pre><code>x = 1\r\nprint(x)</code></pre></body></html>'
    run, _ = _generic_run(tmp_path, source)
    before = {p.relative_to(run): p.read_bytes() for p in run.rglob('*') if p.is_file()}
    assert _command('prepare-preformatted', run) == 0
    assert {p.relative_to(run): p.read_bytes() for p in run.rglob('*') if p.is_file()} == before
    assert not (run / 'preformatted').exists()
    assert _command('extract', run) == 0
    assert [s.source_text for s in read_segments(run / 'segments.jsonl') if s.target] == ['Compile the sample.']


def test_generic_multiple_roots_keep_ordinary_html_and_page_furniture_boundaries(tmp_path):
    # Losing a pre root/ordinary paragraph, or merging through furniture, breaks this.
    source = (b'<html><body><h1>Field notebook</h1><p>Start the experiment.</p>'
              b'<pre id="notes">Observations\nThe sample remains stable.\nNotebook 7 [page 2]\n'
              b'The result MUST be recorded.</pre><p>Compare the next trial.</p>'
              b'<pre id="method">1. Keep the vessel closed.\n+---+\n| V |</pre>'
              b'<p>End of notebook.</p></body></html>')
    run, _ = _generic_run(tmp_path, source)
    assert _command('prepare-preformatted', run) == 0
    _generic_review(run, [
        _block(1, 1, [1], 'heading', 'Observations', {'level': 2}),
        _block(2, 1, [2], 'prose', 'The sample remains stable.'),
        _block(3, 1, [3], 'literal-layout', 'Notebook 7 [page 2]'),
        _block(4, 1, [4], 'prose', 'The result MUST be recorded.'),
        _block(5, 2, [5], 'list-item', 'Keep the vessel closed.',
               {'depth': 0, 'marker_span': {'line_id': 'line-000005', 'start': 0, 'end': 2}}),
        _block(6, 2, [6, 7], 'literal-diagram', '+---+'),
    ])
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0
    assert _command('plan-zones', run) == 0
    targets = [s.source_text for s in read_segments(run / 'segments.jsonl') if s.target]
    assert targets == ['Field notebook', 'Start the experiment.', 'Observations\n',
                       'The sample remains stable.\n', 'The result ⟦WT:000000⟧ be recorded.',
                       'Compare the next trial.', '⟦WT:000000⟧ Keep the vessel closed.\n', 'End of notebook.']
    records = [s for s in read_segments(run / 'segments.jsonl') if s.target]
    assert [p.value for p in records[4].protected] == ['MUST']
    assert [BeautifulSoup(p.value, 'html.parser').text for p in records[6].protected] == ['1.']
    soup = BeautifulSoup((run / 'preformatted-source.html').read_bytes().decode(), 'html.parser')
    assert [n.text for n in soup.select('[data-wt-preformatted-literal]')] == ['Notebook 7 [page 2]\n', '+---+\n| V |']
    assert (run / 'source.html').read_bytes() == source


def test_generic_long_document_packages_preserve_targets_across_boundary(tmp_path):
    # Truncation/context-as-target or prohibiting safe cross-package blocks breaks this.
    source = ('<html><body><pre>' + '\n'.join(['Observe the specimen.'] * 201) + '</pre></body></html>').encode()
    run, _ = _generic_run(tmp_path, source)
    assert _command('prepare-preformatted', run) == 0
    packages = [json.loads(p.read_bytes()) for p in sorted((run / 'preformatted/packages').glob('*.json'))]
    assert [len(p['target_lines']) for p in packages] == [200, 1]
    assert packages[0]['target_lines'][-1] == 'line-000200'
    assert packages[1]['target_lines'] == ['line-000201']
    _generic_review(run, [_block(1, 1, range(1, 202), 'prose', 'Observe the specimen.')])
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0
    targets = [s.source_text for s in read_segments(run / 'segments.jsonl') if s.target]
    assert len(targets) == 1
    assert targets[0].count('Observe the specimen.') == 201


def test_numbered_parentheses_stay_exact_as_protected_list_markers(tmp_path):
    source = (b'<html><body><pre>   (1)  Open the valve.\n'
              b'   (12) Close the valve.</pre></body></html>')
    run, _ = _generic_run(tmp_path, source)
    assert _command('prepare-preformatted', run) == 0
    _generic_review(run, [
        _block(1, 1, [1], 'list-item', 'Open the valve.',
               {'depth': 0, 'marker_span': {'line_id': 'line-000001', 'start': 3, 'end': 6}}),
        _block(2, 1, [2], 'list-item', 'Close the valve.',
               {'depth': 0, 'marker_span': {'line_id': 'line-000002', 'start': 3, 'end': 7}}),
    ])
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0

    segments = [s for s in read_segments(run / 'segments.jsonl') if s.target]
    assert [s.source_text for s in segments] == [
        '⟦WT:000000⟧  Open the valve.\n', '⟦WT:000000⟧ Close the valve.',
    ]
    assert [[BeautifulSoup(token.value, 'html.parser').get_text() for token in s.protected]
            for s in segments] == [['   (1)'], ['   (12)']]
    soup = BeautifulSoup((run / 'preformatted-source.html').read_bytes(), 'html.parser')
    assert [item.get_text() for item in soup.select('[role="listitem"]')] == [
        '   (1)  Open the valve.\n', '   (12) Close the valve.',
    ]
    assert (run / 'source.html').read_bytes() == source


@pytest.mark.parametrize('mutation', ['foreign-line', 'wrong-hash', 'outside-column'])
def test_generic_malformed_wrapped_url_review_fails_before_projection(tmp_path, mutation):
    # Accepting guessed URL bytes, foreign endpoints or invalid offsets breaks this.
    run, _ = _generic_run(tmp_path, b'<html><body><pre>See https://data.example/\r\nnotes?a=1&amp;b=2 now.</pre></body></html>')
    assert _command('prepare-preformatted', run) == 0
    span = {'kind': 'url', 'start_line_id': 'line-000001', 'start_column': 4,
            'end_line_id': 'line-000002', 'end_column': 13,
            'source_sha256': hashlib.sha256(b'https://data.example/\r\nnotes?a=1&b=2').hexdigest()}
    if mutation == 'foreign-line':
        span['end_line_id'] = 'line-000003'
    elif mutation == 'wrong-hash':
        span['source_sha256'] = hashlib.sha256(b'https://data.example/notes?a=1&b=2').hexdigest()
    else:
        span['end_column'] = 500
    _generic_review(run, [_block(1, 1, [1, 2], 'prose', 'See ', spans=[span])])
    assert _command('materialize-preformatted', run) == 4
    assert not (run / 'preformatted-source.html').exists()
    assert not (run / 'preformatted/provenance.json').exists()


def test_generic_wrapped_url_keeps_decoded_entities_and_line_separators(tmp_path):
    # Flattening a protected URL or hashing HTML entities instead of decoded text fails.
    source = b'<html><body><pre>See https://data.example/\r\nnotes?a=1&amp;b=2 now.</pre></body></html>'
    run, _ = _generic_run(tmp_path, source)
    assert _command('prepare-preformatted', run) == 0
    _generic_review(run, [_block(1, 1, [1, 2], 'prose', 'See ', spans=[{
        'kind': 'url', 'start_line_id': 'line-000001', 'start_column': 4,
        'end_line_id': 'line-000002', 'end_column': 13,
        'source_sha256': hashlib.sha256(b'https://data.example/\r\nnotes?a=1&b=2').hexdigest()}])])
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0
    soup = BeautifulSoup((run / 'preformatted-source.html').read_bytes().decode(), 'html.parser')
    assert soup.select_one('[data-wt-preformatted-url]').text == 'https://data.example/\r\nnotes?a=1&b=2'


def test_generic_missing_scoped_css_cannot_reenter_legacy_extraction(tmp_path):
    # Treating a projected run with missing generated CSS as legacy breaks this.
    run, _ = _generic_run(tmp_path, b'<html><body><pre>Retain the instrument log.</pre></body></html>')
    assert _command('prepare-preformatted', run) == 0
    _generic_review(run, [_block(1, 1, [1], 'prose', 'Retain the instrument log.')])
    assert _command('materialize-preformatted', run) == 0
    css = next((run / 'assets').glob('wt-preformatted-*.css'))
    css.unlink()
    assert _command('extract', run) == 4
    assert not (run / 'segments.jsonl').exists()


def test_preformatted_pipeline_runs_real_commands_and_preserves_capture(tmp_path, capsys):
    # Missing source selection, CR-preserving QA reads or generated CSS binding breaks this.
    run, output = _assembled(tmp_path)
    captured = {name: (run / name).read_bytes()
                for name in ('source.html', 'capture.json', 'assets/theme.css')}
    assert _command('qa', run, output) == 0
    manifest = json.loads((output / 'manifest.json').read_bytes())
    assert manifest['qa_status'] == 'passed'
    summary = manifest['normalization']
    assert summary['schema_version'] == '1.0'
    assert summary['policy'] == 'prose-reflow-literals-preserved'
    assert summary['translated_blocks'] == 1
    assert summary['preserved_reasons'] == {'literal-table': 1}
    assert summary['source_sha256'] == hashlib.sha256(SOURCE).hexdigest()
    record = json.loads((run / 'preformatted/provenance.json').read_bytes())
    assert record['marked_sha256'] == hashlib.sha256((run / 'preformatted-source.html').read_bytes()).hexdigest()
    assert record['review_sha256'] != summary['review_sha256']
    for asset in summary['generated_assets']:
        assert hashlib.sha256((output / asset['path']).read_bytes()).hexdigest() == asset['sha256']
        assert asset['path'] not in manifest['capture_metadata']['fingerprints']
    assert manifest['capture_metadata'] == json.loads(captured['capture.json'])
    assert '## Preformatted normalization' in (output / 'review-report.md').read_text(encoding='utf-8')
    soup = BeautifulSoup((output / 'index.html').read_bytes().decode(), 'html.parser')
    assert soup.find(id='guide')['href'] == '#manual'
    assert soup.find(id='guide').text == '안내서'
    assert soup.find(id='code').text == 'A\r\nB'
    assert soup.select_one('[data-wt-preformatted-url]').text == 'https://exam\r\nple.test/a?x=1&y=2'
    assert soup.select_one('[data-wt-preformatted-literal]').text == '+---+\r\n| A |'
    assert len(manifest['screenshots']) == 2
    assert all(Path(p).read_bytes().startswith(b'\x89PNG') for p in manifest['screenshots'])
    assert all((run / name).read_bytes() == value for name, value in captured.items())
    statuses = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert all(s['status'] == 'ok' and s['exit_code'] == 0 for s in statuses)


def test_projected_fixed_width_wrapper_passes_mobile_qa(tmp_path, capsys):
    # The legacy table's intrinsic width is set by its unwrapped grid. A
    # separate long inline term exercises the page-level wrap fallback.
    from playwright.sync_api import sync_playwright

    literal = b'+---+\r\n| A |' + b'A' * 96
    source = (SOURCE.replace(b'<pre id="manual">',
                             b'<div id="legacy" style="width: 560px;\n\tDISPLAY : table;'
                             b' --test: &quot;&lt;/style&gt;&quot;"><pre id="manual">')
              .replace(b'+---+\r\n| A |</pre>', literal + b'</pre></div>')
              .replace(b'</body>', b'<aside><code>' + b'longidentifier' * 7 + b'</code></aside></body>'))
    run, output = _approved_run(tmp_path, source)
    held = {path.relative_to(run): path.read_bytes()
            for path in [run / 'source.html', run / 'capture.json', run / 'preformatted-source.html',
                         run / 'preformatted/provenance.json', *(run / 'assets').iterdir()]}
    assert held[Path('source.html')] == source
    assert _command('assemble', run, output) == 0
    capsys.readouterr()
    status = _command('qa', run, output)
    result = capsys.readouterr()
    assert status == 0, result.out + result.err

    final = output / 'index.html'
    markup = final.read_bytes()
    assert literal in markup
    assert literal.replace(b'\r', b'&#13;') in held[Path('preformatted-source.html')]
    assert all((run / path).read_bytes() == value for path, value in held.items())
    assert all((output / path).read_bytes() == value
               for path, value in held.items() if path.parts[0] == 'assets')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page(viewport={'width': 390, 'height': 844})
            page.goto(final.as_uri())
            assert page.evaluate('document.documentElement.scrollWidth') == 390
            assert page.locator('[data-wt-preformatted-literal]').evaluate(
                "(node) => node.scrollWidth > node.clientWidth && getComputedStyle(node).overflowX === 'auto'"
            )
            assert page.locator('#legacy').evaluate('(node) => getComputedStyle(node).display') == 'block'

            page.set_viewport_size({'width': 1440, 'height': 900})
            assert page.locator('#legacy').evaluate('(node) => getComputedStyle(node).display') == 'table'
        finally:
            browser.close()
    style = BeautifulSoup(markup.decode(), 'html.parser').select_one('style[data-wt-mobile-layout]')
    assert style is not None
    final.write_bytes(markup.replace(str(style).encode(), b'', 1))
    assert _command('qa', run, output) == 6
    assert 'required QA checks failed: viewport-horizontal-overflow' in capsys.readouterr().err
    _no_pass(output)


@pytest.mark.parametrize('mutation', ['grid', 'code-newline', 'url', 'href', 'id', 'css',
                                      'source', 'capture', 'analysis', 'package',
                                      'review', 'provenance', 'derived', 'segments'])
def test_preformatted_qa_rejects_literal_or_provenance_tampering(tmp_path, mutation):
    # Omitting either pre-browser provenance or literal/CSS checking would admit these.
    run, output = _assembled(tmp_path)
    if mutation in {'grid', 'code-newline', 'url', 'href', 'id'}:
        path = output / 'index.html'
        before, after = {'grid': (b'| A |', b'| X |'),
                         'code-newline': (b'A\r\nB', b'A\nB'),
                         'url': (b'ple.test/a?x=1', b'ple.test/a?x=9'),
                         'href': (b'href="#manual"', b'href="#code"'),
                         'id': (b'id="guide"', b'id="changed"')}[mutation]
        assert before in path.read_bytes()
        path.write_bytes(path.read_bytes().replace(before, after))
    elif mutation == 'css':
        path = next((output / 'assets').glob('wt-preformatted-*.css'))
        path.write_bytes(path.read_bytes() + b'body { display:none }')
    else:
        path = {'source': run / 'source.html', 'capture': run / 'capture.json',
                'analysis': run / 'preformatted/analysis.json',
                'package': next((run / 'preformatted/packages').glob('*.json')),
                'review': run / 'preformatted/review.json',
                'provenance': run / 'preformatted/provenance.json',
                'derived': run / 'preformatted-source.html',
                'segments': run / 'segments.jsonl'}[mutation]
        if mutation in {'capture', 'provenance'}:
            value = json.loads(path.read_bytes())
            if mutation == 'capture':
                value['fingerprints']['source.html'] = '0' * 64
            else:
                value['source_sha256'] = '0' * 64
            path.write_bytes(canonical_bytes(value))
        else:
            path.write_bytes(path.read_bytes() + b'\n')
    assert _command('qa', run, output) != 0
    _no_pass(output)


@pytest.mark.parametrize('boundary', ['after-browser', 'after-publication'])
@pytest.mark.parametrize('target', ['source', 'capture', 'analysis', 'package', 'review',
                                    'provenance', 'derived', 'segments', 'source-css',
                                    'captured-css', 'output', 'css', 'replacement'])
def test_preformatted_qa_changes_at_acceptance_boundaries_leave_no_pass(
    tmp_path, monkeypatch, boundary, target
):
    # Late verification without owned cleanup would leave a newly published stale PASS.
    run, output = _assembled(tmp_path)
    path = {'source': run / 'source.html', 'capture': run / 'capture.json',
            'analysis': run / 'preformatted/analysis.json',
            'package': next((run / 'preformatted/packages').glob('*.json')),
            'review': run / 'preformatted/review.json',
            'provenance': run / 'preformatted/provenance.json',
            'derived': run / 'preformatted-source.html', 'segments': run / 'segments.jsonl',
            'source-css': next((run / 'assets').glob('wt-preformatted-*.css')),
            'captured-css': run / 'assets/theme.css', 'output': output / 'index.html',
            'replacement': output / 'index.html',
            'css': next((output / 'assets').glob('wt-preformatted-*.css')),
            'capture': run / 'capture.json'}[target]
    replacements = []
    def mutate():
        if target == 'replacement':
            replacement = output / 'replacement.html'
            replacement.write_bytes(path.read_bytes())
            observed = {}
            replacements.append(observed)
            _attempt_held_replacement(replacement, path, observed)
            if not observed['completed']:
                # The attack was prevented. Still exercise failed acceptance,
                # rather than treating an unmodified output as a mutation.
                raise ValueError('acceptance stopped after native replacement denial')
        else:
            path.write_bytes(path.read_bytes() + b'\n')
    if boundary == 'after-browser':
        import supertranslator.qa as qa
        real = qa._run_browser_checks
        def change(*args):
            result = real(*args)
            mutate()
            return result
        monkeypatch.setattr(qa, '_run_browser_checks', change)
    else:
        real = cli._publish_qa_evidence
        def change(*args, **kwargs):
            real(*args, **kwargs)
            mutate()
        monkeypatch.setattr(cli, '_publish_qa_evidence', change)
    assert _command('qa', run, output) != 0
    _no_pass(output)
    if target == 'replacement':
        assert len(replacements) == 1
        _assert_foreign_replacement_survives(replacements[0])


def test_preformatted_pending_and_projected_state_do_not_allow_wrong_consumers(tmp_path):
    run, output = _run(tmp_path)
    assert _command('prepare-preformatted', run) == 0
    assert _command('extract', run) == 4
    assert not (run / 'segments.jsonl').exists()
    assert _command('materialize-preformatted', run) == 4
    _review_classification(run)
    assert _command('materialize-preformatted', run) == 0
    assert _command('assemble', run, output) != 0
    assert _command('qa', run, output) != 0
    _no_pass(output)


def test_legacy_web_and_pdf_contracts_need_no_preformatted_files(tmp_path):
    # No eligible preformatted state must not make normal source/capture mutation invalid.
    run, _ = _run(tmp_path)
    source = b'<html><body><p>Ordinary legacy source.</p></body></html>'
    (run / 'source.html').write_bytes(source)
    capture = json.loads((run / 'capture.json').read_bytes())
    capture['fingerprints']['source.html'] = hashlib.sha256(source).hexdigest()
    (run / 'capture.json').write_bytes(canonical_bytes(capture))
    assert _command('prepare-preformatted', run) == 0
    assert not (run / 'preformatted').exists()
    assert _command('extract', run) == 0
    assert (run / 'source.html').read_bytes() != source
    assert not (run / 'preformatted').exists()
    updated = json.loads((run / 'capture.json').read_bytes())
    assert set(updated['fingerprints']) == {'source.html', 'assets/theme.css'}
    assert updated['fingerprints']['source.html'] == hashlib.sha256((run / 'source.html').read_bytes()).hexdigest()
    assert set(read_segments(run / 'segments.jsonl')[0].to_dict()) == {
        'id', 'locator', 'semantic_type', 'heading_path', 'source_text',
        'protected', 'context_ids', 'target'}


def test_direct_qa_cannot_omit_normalization_for_known_preformatted_state(tmp_path):
    from supertranslator.models import QAInputs, MasterReview
    from supertranslator.qa import run_qa
    run, output = _assembled(tmp_path)
    result = run_qa(QAInputs(run / 'preformatted-source.html', output / 'index.html',
                            'https://example.com/', {'s'}, {'s'}, [], [],
                            run / 'qa-screenshots', MasterReview([], {}, {})))
    assert not result.passed
    assert 'preformatted-provenance' in {f.code for f in result.required_findings}
    assert result.screenshots == []


def test_stale_previous_pass_is_quarantined_not_restored_on_invalid_input(tmp_path):
    run, output = _assembled(tmp_path)
    old_manifest = b'{"qa_status":"passed","unrelated":true}\n'
    old_report = b'# Unrelated prior report\n**PASS**\n'
    (output / 'manifest.json').write_bytes(old_manifest)
    (output / 'review-report.md').write_bytes(old_report)
    review = run / 'preformatted/review.json'
    review.write_bytes(review.read_bytes() + b'\n')
    assert _command('qa', run, output) == 6
    _no_pass(output)
    recovery = list(output.glob('.qa-evidence-*'))
    assert len(recovery) == 1
    assert (recovery[0] / 'prior-manifest.json').read_bytes() == old_manifest
    assert (recovery[0] / 'prior-review-report.md').read_bytes() == old_report


def test_preformatted_qa_rejects_foreign_screenshot_directory(tmp_path):
    run, output = _assembled(tmp_path)
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'sentinel').write_bytes(b'untouched')
    (run / 'qa-screenshots').symlink_to(outside, target_is_directory=True)
    assert _command('qa', run, output) == 6
    assert list(outside.iterdir()) == [outside / 'sentinel']
    assert (outside / 'sentinel').read_bytes() == b'untouched'
    _no_pass(output)


def test_empty_preformatted_extraction_is_not_successful_translation(tmp_path):
    run, output = _run(tmp_path)
    assert _command('prepare-preformatted', run) == 0
    _review_classification(run)
    path = run / 'preformatted/review.json'
    review = json.loads(path.read_bytes())
    review['blocks'] = [{**review['blocks'][1], 'id': 'block-000001',
                         'line_ids': ['line-000001', 'line-000002', 'line-000003', 'line-000004']}]
    path.write_bytes(canonical_bytes(review))
    assert _command('materialize-preformatted', run) == 0
    assert _command('extract', run) == 0
    assert (run / 'segments.jsonl').read_bytes() == b''
    assert _command('plan-zones', run) == 0
    (run / 'translations').mkdir()
    (run / 'glossary.json').write_text('{}\n', encoding='utf-8')
    (run / 'review.json').write_text('{"unresolved_required":[],"retries":{},"section_findings":{}}\n', encoding='utf-8')
    assert _command('assemble', run, output) != 0
    # A caller can use the old low-level assembler, but neither public QA nor
    # direct typed QA may certify this zero-target extraction as a translation.
    from supertranslator.assemble import assemble_page
    from supertranslator.models import QAInputs, MasterReview
    from supertranslator.preformatted_contract import NormalizationSummary
    from supertranslator.qa import run_qa
    assemble_page(run / 'preformatted-source.html', {}, {}, {}, output, 'https://example.com/')
    assert _command('qa', run, output) == 6
    summary = NormalizationSummary.from_dict(json.loads((run / 'preformatted/provenance.json').read_bytes())['summary'])
    result = run_qa(QAInputs(run / 'preformatted-source.html', output / 'index.html',
                            'https://example.com/', set(), set(), [], [],
                            run / 'qa-screenshots', MasterReview([], {}, {}), normalization=summary))
    assert not result.passed
    assert 'translation-coverage' in {f.code for f in result.required_findings}
    assert result.screenshots == []
    _no_pass(output)


def test_foreign_report_replacement_survives_failed_postpublication_check(tmp_path, monkeypatch):
    run, output = _assembled(tmp_path)
    real = cli._publish_qa_evidence
    foreign = b'# Foreign report\nnot transaction owned\n'
    replacements = []
    def replace_report(*args, **kwargs):
        real(*args, **kwargs)
        replacement = output / 'foreign.md'
        replacement.write_bytes(foreign)
        observed = {}
        replacements.append(observed)
        _attempt_held_replacement(replacement, output / 'review-report.md', observed)
        if not observed['completed']:
            raise ValueError('acceptance stopped after native report replacement denial')
    monkeypatch.setattr(cli, '_publish_qa_evidence', replace_report)
    assert _command('qa', run, output) == 6
    assert not (output / 'manifest.json').exists()
    assert len(replacements) == 1
    _assert_foreign_replacement_survives(replacements[0])
    if replacements[0]['completed']:
        assert (output / 'review-report.md').read_bytes() == foreign
    else:
        assert not (output / 'review-report.md').exists()


def test_recovery_snapshot_failure_does_not_delete_prior_evidence(tmp_path, monkeypatch):
    import supertranslator.pdf_extract_transaction as transaction
    run, output = _assembled(tmp_path)
    prior = {'manifest.json': b'{"qa_status":"failed"}\n',
             'review-report.md': b'# Previous FAIL evidence\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    real = transaction._write_private_file
    def fail_backup(directory, name, payload):
        if name == 'prior-manifest.json':
            raise OSError('injected recovery storage failure')
        return real(directory, name, payload)
    monkeypatch.setattr(transaction, '_write_private_file', fail_backup)
    assert _command('qa', run, output) == 6
    assert {(name): (output / name).read_bytes() for name in prior} == prior


def test_dangling_preformatted_state_cannot_leave_prior_pass_or_omit_provenance(tmp_path):
    from supertranslator.models import QAInputs, MasterReview
    from supertranslator.qa import run_qa
    run, output = _assembled(tmp_path)
    prior = {'manifest.json': b'{"qa_status":"passed"}\n',
             'review-report.md': b'# Prior result\n**PASS**\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    (run / 'preformatted').rename(run / 'saved-state')
    (run / 'preformatted').symlink_to(run / 'missing-state', target_is_directory=True)
    (run / 'preformatted-source.html').unlink()
    # The selector already rejects this orphan. The regression is stale PASS
    # cleanup/classification, not a claim that the old selector approves it.
    assert _command('qa', run, output) != 0
    _no_pass(output)
    recovery = next(output.glob('.qa-evidence-*'))
    for name, payload in prior.items():
        assert (recovery / ('prior-' + name)).read_bytes() == payload
    result = run_qa(QAInputs(run / 'source.html', output / 'index.html',
                            'https://example.com/', {'s'}, {'s'}, [], [],
                            run / 'qa-screenshots', MasterReview([], {}, {})))
    assert not result.passed
    assert 'preformatted-provenance' in {f.code for f in result.required_findings}


def _orphan_state(run, kind):
    if kind == 'orphan-css':
        (run / 'assets/wt-preformatted-orphan.css').write_bytes(b'/* orphan */')
    elif kind == 'interrupted':
        (run / '.preformatted-interrupted').mkdir()
    elif kind == 'interrupted-link':
        (run / '.preformatted-interrupted').symlink_to(run / 'missing')
    elif kind == 'sibling-derived':
        (run / 'preformatted-source.html').write_bytes(b'orphan derived')
    else:
        raise AssertionError(kind)


@pytest.mark.parametrize('kind', ['orphan-css', 'interrupted', 'interrupted-link', 'sibling-derived'])
def test_orphan_qa_quarantines_prior_pass_using_the_runtime_state_indicators(tmp_path, kind):
    # A partial state must not select legacy evidence handling on selector rejection.
    run, output = _run(tmp_path)
    _orphan_state(run, kind)
    output.mkdir()
    (output / 'index.html').write_bytes(SOURCE)
    prior = {'manifest.json': b'{"qa_status":"passed","old":true}\n',
             'review-report.md': b'# Prior PASS\n**PASS**\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    assert _command('qa', run, output) == 6
    _no_pass(output)
    for name, payload in prior.items():
        assert any(path.read_bytes() == payload
                   for path in output.glob('.qa-evidence-*/prior-' + name))


@pytest.mark.parametrize('kind', ['orphan-css', 'interrupted', 'interrupted-link', 'sibling-derived'])
def test_direct_qa_requires_normalization_for_each_lexical_orphan_indicator(tmp_path, kind):
    from supertranslator.models import QAInputs, MasterReview
    from supertranslator.qa import run_qa
    run, output = _run(tmp_path)
    _orphan_state(run, kind)
    output.mkdir()
    (output / 'index.html').write_bytes(SOURCE)
    result = run_qa(QAInputs(run / 'source.html', output / 'index.html',
                            'https://example.com/', {'s'}, {'s'}, [], [],
                            run / 'qa-screenshots', MasterReview(['stop before browser'], {}, {})))
    assert not result.passed
    assert {f.code for f in result.required_findings} == {'preformatted-provenance'}
    assert result.screenshots == []


@pytest.mark.parametrize('boundary', ['before-publication', 'after-publication'])
@pytest.mark.parametrize('mutation', ['in-place-edit', 'same-byte-replacement'])
def test_recovery_tampering_resecures_exact_owned_bytes_before_original_cleanup(
    tmp_path, boundary, mutation
):
    from supertranslator.models import MasterReview, QAResult
    output = tmp_path / 'output'
    output.mkdir()
    prior = {'manifest.json': b'{"qa_status":"failed","original":true}\n',
             'review-report.md': b'# Exact original FAIL\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    failure = ValueError('subsequent acceptance validation failed')
    replacement = None
    with pytest.raises(ValueError) as raised:
        with cli._preformatted_qa_evidence(output) as transaction:
            if boundary == 'after-publication':
                transaction.publish(QAResult(False, [], [], []), MasterReview([], {}, {}), None)
            backup = next(output.glob('.qa-evidence-*/prior-manifest.json'))
            if mutation == 'in-place-edit':
                backup.write_bytes(b'corrupt private recovery\n')
            else:
                foreign = output / 'foreign-backup.json'
                foreign.write_bytes(prior['manifest.json'])
                replacement = _attempt_held_replacement(foreign, backup)
            if boundary == 'before-publication':
                transaction.publish(QAResult(False, [], [], []), MasterReview([], {}, {}), None)
            raise failure
    assert raised.value is failure
    _no_pass(output)
    for name, payload in prior.items():
        exact = [path for path in output.glob('.qa-evidence-*/prior-' + name)
                 if path.read_bytes() == payload]
        assert exact, f'exact original {name} was lost'
        if name == 'manifest.json' and replacement is not None and replacement['completed']:
            assert any((path.stat().st_dev, path.stat().st_ino) != replacement['foreign_identity'] for path in exact)
    if replacement is not None:
        _assert_foreign_replacement_survives(replacement)


def test_failed_resecuring_of_edited_backup_preserves_the_unbacked_original(tmp_path, monkeypatch):
    import supertranslator.pdf_assemble as storage
    output = tmp_path / 'output'
    output.mkdir()
    prior = {'manifest.json': b'{"qa_status":"failed","original":true}\n',
             'review-report.md': b'# Exact previous report\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    failure = ValueError('validation failed before publication')
    with pytest.raises(ValueError) as raised:
        with cli._preformatted_qa_evidence(output):
            backup = next(output.glob('.qa-evidence-*/prior-manifest.json'))
            backup.write_bytes(b'corrupt recovery\n')
            def no_storage(*args):
                raise OSError('fresh recovery storage unavailable')
            monkeypatch.setattr(storage, '_create_anchored_binary_file', no_storage)
            raise failure
    assert raised.value is failure
    assert (output / 'manifest.json').read_bytes() == prior['manifest.json']
    _no_pass(output)


@pytest.mark.parametrize('later_mutation', ['in-place-edit', 'same-byte-replacement'])
def test_recovery_can_repair_again_after_its_first_fresh_snapshot_is_changed(tmp_path, later_mutation):
    from supertranslator.models import MasterReview, QAResult
    output = tmp_path / 'output'
    output.mkdir()
    original = b'{"qa_status":"failed","exact_original":true}\n'
    (output / 'manifest.json').write_bytes(original)
    (output / 'review-report.md').write_bytes(b'# Prior exact FAIL\n')
    failure = ValueError('failure after repeated recovery tampering')
    replacement_attempt = None
    with pytest.raises(ValueError) as raised:
        with cli._preformatted_qa_evidence(output) as transaction:
            first = next(output.glob('.qa-evidence-*/prior-manifest.json'))
            first.write_bytes(b'first corrupted snapshot\n')
            transaction.publish(QAResult(False, [], [], []), MasterReview([], {}, {}), None)
            fresh = next(path for path in output.glob('.qa-evidence-*/prior-manifest.json')
                         if path.read_bytes() == original)
            assert fresh != first
            if later_mutation == 'in-place-edit':
                fresh.write_bytes(b'second corrupted snapshot\n')
            else:
                replacement = output / 'foreign-second-snapshot.json'
                replacement.write_bytes(original)
                replacement_attempt = _attempt_held_replacement(replacement, fresh)
            raise failure
    assert raised.value is failure
    _no_pass(output)
    exact = [path for path in output.glob('.qa-evidence-*/prior-manifest.json')
             if path.read_bytes() == original]
    assert exact
    if replacement_attempt is not None:
        _assert_foreign_replacement_survives(replacement_attempt)
        if replacement_attempt['completed']:
            assert any((path.stat().st_dev, path.stat().st_ino) != replacement_attempt['foreign_identity'] for path in exact)


@pytest.mark.parametrize('failure_type', [None, OSError, KeyboardInterrupt])
def test_prior_evidence_handles_close_before_real_no_clobber_publication(
    tmp_path, monkeypatch, failure_type
):
    # A live old descriptor leaves the destination delete-pending on Windows.
    # Observe real descriptor state at the real publisher, without OS simulation.
    import supertranslator.pdf_assemble as storage
    from supertranslator.models import MasterReview, QAResult
    output = tmp_path / 'output'
    output.mkdir()
    prior = {'manifest.json': b'{"qa_status":"failed","original":true}\n',
             'review-report.md': b'# Exact previous FAIL\n'}
    for name, payload in prior.items():
        (output / name).write_bytes(payload)
    originals = {}
    real_open = storage._open_anchored_input_file
    real_publish = storage._publish_new_file
    failure = failure_type('interrupted after report publication') if failure_type else None

    def track_original(directory, name, context):
        opened = real_open(directory, name, context)
        if context == 'prior QA evidence':
            originals[name] = opened
        return opened

    def publish_with_released_prior(source, source_name, destination, name):
        assert originals[name].stream.closed, 'prior evidence descriptor is still live'
        published = real_publish(source, source_name, destination, name)
        if failure is not None and name == 'review-report.md':
            # The real publisher returned ownership to this wrapper. Release its
            # returned handle before injecting a no-return exceptional boundary.
            storage._close_published_file(published)
            raise failure
        return published

    monkeypatch.setattr(storage, '_open_anchored_input_file', track_original)
    monkeypatch.setattr(storage, '_publish_new_file', publish_with_released_prior)

    def publish():
        with cli._preformatted_qa_evidence(output) as transaction:
            transaction.publish(QAResult(False, [], [], []), MasterReview([], {}, {}), None)

    if failure is None:
        publish()
        assert json.loads((output / 'manifest.json').read_bytes())['qa_status'] == 'failed'
        assert (output / 'review-report.md').read_bytes() != prior['review-report.md']
        assert not list(output.glob('.qa-evidence-*'))
    else:
        with pytest.raises(failure_type) as raised:
            publish()
        assert raised.value is failure
        assert not (output / 'manifest.json').exists()
        assert not (output / 'review-report.md').exists()
        for name, payload in prior.items():
            assert any(p.read_bytes() == payload for p in output.glob('.qa-evidence-*/prior-' + name))
    assert all(opened.stream.closed for opened in originals.values())


def test_repeated_real_preformatted_qa_replaces_legitimate_prior_evidence(tmp_path):
    run, output = _assembled(tmp_path)
    raw = {name: (run / name).read_bytes() for name in ('source.html', 'capture.json')}
    assert _command('qa', run, output) == 0
    first = json.loads((output / 'manifest.json').read_bytes())
    assert first['qa_status'] == 'passed'
    assert _command('qa', run, output) == 0
    second = json.loads((output / 'manifest.json').read_bytes())
    assert second['qa_status'] == 'passed'
    assert second['normalization'] == first['normalization']
    assert not list(output.glob('.qa-evidence-*'))
    assert all((run / name).read_bytes() == payload for name, payload in raw.items())


@pytest.mark.parametrize('failure_type', [None, OSError, KeyboardInterrupt])
def test_qa_stage_cleanup_preserves_foreign_children_and_closes_anchor(tmp_path, monkeypatch, failure_type):
    import supertranslator.pdf_assemble as storage
    from supertranslator.models import MasterReview, QAResult
    output = tmp_path / 'output'
    output.mkdir()
    stages = []
    real_create = storage._create_unique_child_directory
    def track_stage(*args):
        result = real_create(*args)
        stages.append(result[1])
        return result
    monkeypatch.setattr(storage, '_create_unique_child_directory', track_stage)
    failure = failure_type('stop after a foreign child appeared') if failure_type else None
    observed = {}
    def publish():
        with cli._preformatted_qa_evidence(output) as transaction:
            transaction.publish(QAResult(False, [], [], []), MasterReview([], {}, {}), None)
            child = stages[0].path / 'foreign.txt'
            child.write_bytes(b'foreign child must survive\n')
            observed['path'] = child
            observed['identity'] = (child.stat().st_dev, child.stat().st_ino)
            if failure is not None:
                raise failure
    if failure is None:
        publish()
    else:
        with pytest.raises(failure_type) as caught:
            publish()
        assert caught.value is failure
        assert not (output / 'manifest.json').exists()
        assert not (output / 'review-report.md').exists()
    child = observed['path']
    assert (child.stat().st_dev, child.stat().st_ino) == observed['identity']
    assert child.read_bytes() == b'foreign child must survive\n'
    assert stages[0].descriptor is None and stages[0].path_anchor is None


def test_qa_stage_cleanup_preserves_foreign_directory_identity(tmp_path):
    from supertranslator.models import MasterReview, QAResult
    output = tmp_path / 'output'
    output.mkdir()
    failure = ValueError('stop after stage directory replacement')
    with pytest.raises(ValueError) as caught:
        with cli._preformatted_qa_evidence(output) as transaction:
            transaction.publish(QAResult(False, [], [], []), MasterReview([], {}, {}), None)
            stage = next(output.glob('.qa-evidence-*'))
            owned_identity = (stage.stat().st_dev, stage.stat().st_ino)
            moved = output / 'moved-owned-stage'
            foreign = output / 'foreign-stage'
            foreign.mkdir()
            foreign_identity = (foreign.stat().st_dev, foreign.stat().st_ino)
            assert foreign_identity != owned_identity
            try:
                stage.rename(moved)
            except PermissionError as error:
                if os.name != 'nt' or error.winerror not in {5, 32}:
                    raise
                assert (stage.stat().st_dev, stage.stat().st_ino) == owned_identity
                assert list(stage.iterdir()) == []
                preserved = foreign
            else:
                foreign.rename(stage)
                preserved = stage
            raise failure
    assert caught.value is failure
    assert (preserved.stat().st_dev, preserved.stat().st_ino) == foreign_identity
    assert list(preserved.iterdir()) == []
    assert not (output / 'manifest.json').exists()
    assert not (output / 'review-report.md').exists()


@pytest.mark.skipif(os.name != 'nt', reason='requires native Windows checked DELETE-directory handles')
def test_native_windows_qa_removes_empty_owned_stages_and_closes_mutation_handles(tmp_path, monkeypatch):
    import supertranslator.pdf_assemble as storage
    import supertranslator.pdf_qa as pdf_qa
    from supertranslator.models import MasterReview, QAResult
    output = tmp_path / 'output'
    output.mkdir()
    (output / 'manifest.json').write_bytes(b'{"qa_status":"failed","old":true}\n')
    (output / 'review-report.md').write_bytes(b'# Previous FAIL\n')
    handles = []
    real_open = pdf_qa._open_windows_qa_mutation_directory
    def track_handle(*args):
        handle = real_open(*args)
        handles.append(handle)
        return handle
    monkeypatch.setattr(pdf_qa, '_open_windows_qa_mutation_directory', track_handle)
    with cli._preformatted_qa_evidence(output) as transaction:
        # Force a second exact owned recovery directory before successful cleanup.
        backup = next(output.glob('.qa-evidence-*/prior-manifest.json'))
        backup.write_bytes(b'changed backup\n')
        transaction.publish(QAResult(False, [], [], []), MasterReview([], {}, {}), None)
    assert not list(output.glob('.qa-evidence-*'))
    assert len(handles) == 2
    for handle in handles:
        with pytest.raises(storage.PdfAssemblyError):
            storage._windows_file_identity(handle, require_regular=False)
