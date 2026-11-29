#!/usr/bin/env python3
"""Local YAML and release-safety checks; not a hosted Actions execution claim."""
from pathlib import Path
import re
import yaml

root = Path(__file__).resolve().parents[1]
for name in ('ci', 'release'):
    workflow = yaml.safe_load((root / f'.github/workflows/{name}.yml').read_text())
    events = workflow.get('on', workflow.get(True))  # PyYAML's YAML 1.1 boolean key
    assert events, name
    assert workflow['permissions'] == {'contents': 'read'}, name
    for job in workflow['jobs'].values():
        for step in job['steps']:
            if 'uses' in step:
                assert re.fullmatch(r'actions/[a-z-]+@[0-9a-f]{40}', step['uses']), step['uses']
            if 'run' in step:
                assert '${{ inputs.' not in step['run'], 'Pass dispatch inputs through quoted environment variables'
    if name == 'release':
        assert set(events) == {'workflow_dispatch'}
        assert set(events['workflow_dispatch']['inputs']) == {'target_tag', 'target_commit'}
        build, draft = workflow['jobs']['build'], workflow['jobs']['draft']
        assert build['if'] == "github.ref == 'refs/heads/main'"
        assert draft['needs'] == 'build' and draft['environment'] == 'release'
        assert draft['permissions'] == {'contents': 'write', 'actions': 'read'}
        publication = next(s for s in draft['steps'] if 'run' in s)['run']
        assert '--draft' in publication and '--verify-tag' in publication
        assert '--clobber' not in publication and '--draft=false' not in publication
print('CI/release YAML, pinned actions, explicit draft-only release gates and permission separation: OK')
