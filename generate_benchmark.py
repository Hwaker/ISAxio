#!/usr/bin/env python3
"""Generate deterministic, synthetic ContentItem corpora using only stdlib.

This file generates input data. It does not implement the student's application.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
from collections import Counter
from pathlib import Path


def encoded(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--count', type=int, choices=(100, 1000, 10000), required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seed', type=int, default=424242)
    parser.add_argument('--source', type=Path, default=Path(__file__).with_name('content_seed.json'))
    args = parser.parse_args()
    source_bytes = args.source.read_bytes()
    source = json.loads(source_bytes)
    if not isinstance(source, list) or not all(isinstance(item, dict) for item in source):
        parser.error('--source must contain a list of objects')
    public = [item for item in source if item.get('status') == 'published']
    if not public:
        parser.error('--source must contain at least one published item')
    if args.output.resolve() == args.source.resolve():
        parser.error('--output must not overwrite --source')
    # Sorting makes input ordering immaterial. The seeded shuffle determines
    # which base records receive the extra copies when count is not divisible.
    public.sort(key=lambda item: item['id'])
    random.Random(args.seed).shuffle(public)
    result = []
    multiplicity: Counter[str] = Counter()
    for index in range(args.count):
        base = public[index % len(public)]
        item = copy.deepcopy(base)
        item['id'] = f'benchmark-{index + 1:06d}'
        item['slug'] = f'bench-{index + 1:06d}-{base["slug"]}'
        result.append(item)
        multiplicity[base['id']] += 1
    data = encoded(result)
    metadata = {
        'contract_version': 1,
        'synthetic': True,
        'reference_clock': '2026-09-15T09:00:00Z',
        'count': args.count,
        'seed': args.seed,
        'public_count': args.count,
        'source_sha256': hashlib.sha256(source_bytes).hexdigest(),
        'source_record_count': len(source),
        'base_public_count': len(public),
        'base_public_order': [item['id'] for item in public],
        'base_public_multiplicity': dict(sorted(multiplicity.items())),
        'sha256': hashlib.sha256(data).hexdigest(),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(data)
    metadata_path = args.output.with_suffix('.meta.json')
    metadata_path.write_bytes(encoded(metadata))
    print(f'Created {args.output} ({len(result)} records) and {metadata_path}')


if __name__ == '__main__':
    main()
