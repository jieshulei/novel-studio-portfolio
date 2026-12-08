#!/usr/bin/env python3
"""Inspect an existing single-period rank snapshot; never fetch data."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--gender', choices=['male', 'female'])
    parser.add_argument('--category', action='append', default=[])
    parser.add_argument('--list-type', choices=['new', 'read'])
    parser.add_argument('--query', help='literal case-insensitive substring in title or abstract; not a regex')
    parser.add_argument('--stats-time', help='exact statistics period; by default mixed periods are rejected')
    parser.add_argument('--sample-size', type=int, default=5, help='maximum unique books per category')
    parser.add_argument('--output', type=Path, required=True)
    a = parser.parse_args()
    if a.sample_size < 0:
        parser.error('--sample-size must be nonnegative')
    source = a.snapshot.resolve(strict=True)
    dest = a.output.resolve()
    if source == dest or (dest.exists() and os.path.samefile(source, dest)):
        parser.error('output must not overwrite input')
    raw = source.read_bytes()
    def reject_constant(value):
        raise ValueError('non-finite JSON number: ' + value)
    try:
        data = json.loads(raw.decode('utf-8-sig'), parse_constant=reject_constant)
        if not isinstance(data, dict) or not isinstance(data.get('pages'), list) or not isinstance(data.get('rows'), list):
            raise ValueError('snapshot must be an object containing pages and rows arrays')
        pages, rows = data['pages'], data['rows']
        if not all(isinstance(p, dict) for p in pages) or not all(isinstance(r, dict) for r in rows):
            raise ValueError('every page and row must be an object')
        # Fields used for grouping, matching and attribution must have predictable types.
        page_fields = ('url', 'status', 'stats_time')
        row_fields = ('gender', 'list_type', 'category', 'category_id', 'book_id', 'title', 'author', 'abstract', 'source_url', 'stats_time', 'missing_pua')
        for obj, fields in [(p, page_fields) for p in pages] + [(r, row_fields) for r in rows]:
            for field in fields:
                if obj.get(field) is not None and not isinstance(obj[field], (str, int) if field in ('book_id', 'category_id') else str):
                    raise ValueError('invalid type for ' + field)
        # Detect overflow such as 1e999, including in unknown fields, before output exists.
        def check_finite(obj):
            if isinstance(obj, float) and not math.isfinite(obj):
                raise ValueError('non-finite JSON number')
            if isinstance(obj, dict):
                for value in obj.values(): check_finite(value)
            elif isinstance(obj, list):
                for value in obj: check_finite(value)
        check_finite(data)
    except (ValueError, UnicodeError) as exc:
        parser.error(str(exc))
    page_index = {}
    for page in pages:
        if page.get('url'):
            page_index.setdefault(page['url'], []).append(page)
    usable, isolated = [], {'unattributed': 0, 'failed_page': 0, 'conflicting_page': 0, 'period_mismatch_or_missing': 0}
    for row in rows:
        matches = page_index.get(row.get('source_url'), [])
        if not matches:
            isolated['unattributed'] += 1
            continue
        statuses = {p.get('status') for p in matches}
        periods = {p.get('stats_time') for p in matches}
        if len(statuses) != 1 or len(periods) != 1:
            isolated['conflicting_page'] += 1
            continue
        if statuses != {'ok'}:
            isolated['failed_page'] += 1
            continue
        period = row.get('stats_time')
        if not period or periods != {period}:
            isolated['period_mismatch_or_missing'] += 1
            continue
        usable.append(row)
    periods = sorted({r['stats_time'] for r in usable})
    if not a.stats_time and len(periods) > 1:
        parser.error('mixed statistics periods; specify --stats-time')
    if a.stats_time and a.stats_time not in periods:
        parser.error('requested statistics period has no usable rows')
    selected_period = a.stats_time or (periods[0] if periods else None)
    period_excluded = sum(r['stats_time'] != selected_period for r in usable)
    usable = [r for r in usable if r['stats_time'] == selected_period]
    selected = [r for r in usable if (not a.gender or r.get('gender') == a.gender)
                and (not a.list_type or r.get('list_type') == a.list_type)
                and (not a.category or any(c.casefold() in str(r.get('category') or '').casefold() for c in a.category))
                and (not a.query or any(a.query.casefold() in str(r.get(k) or '').casefold() for k in ('title', 'abstract')))]
    groups = {}
    for r in selected:
        key = (r.get('gender'), r.get('category'), r.get('category_id'), r.get('list_type'))
        groups.setdefault(key, []).append(r)
    def valid_count(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
    stats = []
    for key, group in sorted(groups.items(), key=lambda item: tuple(str(x) for x in item[0])):
        counts = [r['read_count'] for r in group if valid_count(r.get('read_count'))]
        stats.append(dict(zip(('gender', 'category', 'category_id', 'list_type'), key),
                          entries=len(group), unique_book_ids=len({str(r['book_id']) for r in group if r.get('book_id')}),
                          valid_read_count_entries=len(counts), median_read_count=statistics.median(counts) if counts else None))
    # Select round-robin across list types within each category, then deduplicate globally.
    categories = sorted({(str(r.get('gender') or ''), str(r.get('category') or ''), str(r.get('category_id') or '')) for r in selected})
    by_id = {}
    for r in selected:
        if r.get('book_id'):
            by_id.setdefault(str(r['book_id']), []).append(r)
    samples, used = [], set()
    def rank(r):
        p = r.get('position')
        return (p if isinstance(p, (int, float)) and not isinstance(p, bool) else float('inf'), str(r.get('book_id') or ''))
    for cat in categories:
        catrows = [r for r in selected if (str(r.get('gender') or ''), str(r.get('category') or ''), str(r.get('category_id') or '')) == cat]
        types = sorted({str(r.get('list_type') or '') for r in catrows})
        queues = {t: sorted((r for r in catrows if str(r.get('list_type') or '') == t), key=rank) for t in types}
        chosen = 0
        while chosen < a.sample_size and any(queues.values()):
            for t in types:
                while queues[t]:
                    row = queues[t].pop(0)
                    bid = str(row.get('book_id') or '')
                    if bid and bid not in used:
                        used.add(bid)
                        appearances = [dict(gender=x.get('gender'), category=x.get('category'), category_id=x.get('category_id'), list_type=x.get('list_type'), position=x.get('position'), source_url=x.get('source_url'), stats_time=x.get('stats_time')) for x in by_id[bid]]
                        samples.append(dict(book_id=bid, title=row.get('title'), author=row.get('author'), abstract=row.get('abstract'), read_count=row.get('read_count'), word_number=row.get('word_number'), missing_pua=row.get('missing_pua'), selected_for_category=cat[1], appearances=appearances))
                        chosen += 1
                        break
                if chosen >= a.sample_size:
                    break
    known = {'gender','list_type','category','category_id','position','book_id','title','author','read_count','word_number','abstract','source_url','stats_time','missing_pua','status_code','last_chapter','last_update_ts'}
    failures = [p for p in pages if p.get('status') != 'ok']
    result = {'source_file': str(source), 'source_sha256': hashlib.sha256(raw).hexdigest(),
              'source': data.get('source'), 'fetched_at': data.get('fetched_at'), 'official_stats_time': data.get('official_stats_time'),
              'pages': {'total': len(pages), 'successful': len(pages)-len(failures), 'failed': len(failures), 'failed_pages': failures, 'page_stats_times': sorted({str(p.get('stats_time')) for p in pages if p.get('stats_time') is not None})},
              'scope': {'gender': a.gender, 'categories_any_substring': a.category, 'list_type': a.list_type, 'query_title_or_abstract': a.query, 'sample_size_per_category': a.sample_size, 'stats_time': selected_period},
              'matched_entries': len(selected), 'matched_unique_book_ids': len(by_id), 'matched_missing_book_id_entries': sum(not r.get('book_id') for r in selected),
              'groups': stats, 'samples': samples,
              'warnings': {'isolated_rows': isolated, 'available_stats_times': periods, 'other_period_rows_excluded': period_excluded, 'rows_with_missing_pua': sum(bool(r.get('missing_pua')) for r in selected), 'missing_pua_values': sorted({str(r['missing_pua']) for r in selected if r.get('missing_pua')}), 'unknown_row_fields': sorted({k for r in rows for k in r if k not in known}), 'unknown_top_level_fields': sorted(set(data) - {'fetched_at','source','official_stats_time','pages','rows','font_map_source','note'}), 'unknown_read_count_entries': sum(not valid_count(r.get('read_count')) for r in selected), 'failed_pages_do_not_indicate_departure': True},
              'trend': 'not_comparable_single_snapshot', 'limitations': ['Historical single snapshot; dates are reproduced as recorded.', 'Samples are quota-limited by category, not overall popularity rankings; a book is selected at most once.', 'No inference about retention, revenue, current trends, or absence from failed pages.']}
    # Fully serialize before opening the destination. An exclusive create prevents
    # overwrite races; a failed write removes only the file created by this run.
    try:
        payload = (json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')
    except (ValueError, TypeError) as exc:
        parser.error('cannot serialize result: ' + str(exc))
    temporary = None
    try:
        # A same-directory temporary file plus hard link publishes complete bytes
        # without replacing an existing destination, including under a race.
        with tempfile.NamedTemporaryFile(mode='wb', dir=dest.parent, prefix='.rank-snapshot-', delete=False) as f:
            temporary = Path(f.name)
            f.write(payload)
        if os.name == 'nt':
            os.rename(temporary, dest)  # Windows rename fails if destination exists.
        else:
            os.link(temporary, dest)
    except FileExistsError:
        parser.error('output already exists')
    except OSError as exc:
        parser.error('cannot publish output: ' + str(exc))
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)



if __name__ == '__main__':
    main()
