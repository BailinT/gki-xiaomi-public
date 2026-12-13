import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone


def request(path, token, method='GET'):
    req = urllib.request.Request('https://api.github.com' + path, method=method,
                                 headers={'Authorization': 'Bearer ' + token,
                                          'Accept': 'application/vnd.github+json',
                                          'X-GitHub-Api-Version': '2022-11-28',
                                          'User-Agent': 'gki-shell-cleanup'})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            return json.loads(body) if body else None
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise RuntimeError('HTTP ' + str(e.code)) from None
        return None


def items(root, key, token):
    page = 1
    while True:
        data = request(root + '?per_page=100&page=' + str(page), token)
        if not data or key not in data:
            return
        rows = data[key]
        yield from rows
        if len(rows) < 100:
            return
        page += 1


def old(item, cutoff):
    dates = [item.get('created_at'), item.get('updated_at')]
    if not all(dates):
        return False
    return all(datetime.fromisoformat(v.replace('Z', '+00:00')) < cutoff for v in dates)


def main():
    repo = os.environ['GITHUB_REPOSITORY']
    token = os.environ['GITHUB_TOKEN']
    days = int(os.environ.get('CLEANUP_RETENTION_DAYS', '3'))
    dry = os.environ.get('CLEANUP_DRY_RUN', 'false') == 'true'
    keep = {int(x) for x in os.environ.get('CLEANUP_KEEP_RUN_IDS', '').split(',') if x.strip()}
    keep.add(int(os.environ['GITHUB_RUN_ID']))
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    ahours = float(os.environ.get('CLEANUP_ARTIFACT_RETENTION_HOURS', '6'))
    acutoff = datetime.now(timezone.utc) - timedelta(hours=ahours)
    root = '/repos/' + repo
    counts = {'artifacts': 0, 'runs': 0, 'dry_run': dry, 'days': days, 'artifact_hours': ahours}

    for art in list(items(root + '/actions/artifacts', 'artifacts', token)):
        if not old(art, acutoff):
            continue
        rid = (art.get('workflow_run') or {}).get('id')
        if rid is not None:
            if int(rid) in keep:
                continue
            run = request(root + '/actions/runs/' + str(int(rid)), token)
            if run is None or run.get('status') != 'completed' or not old(run, acutoff):
                continue
        if not dry:
            request(root + '/actions/artifacts/' + str(int(art['id'])), token, 'DELETE')
        counts['artifacts'] += 1

    for run in list(items(root + '/actions/runs', 'workflow_runs', token)):
        if int(run['id']) in keep or run.get('status') != 'completed' or not old(run, cutoff):
            continue
        full = request(root + '/actions/runs/' + str(run['id']), token)
        if full is None or full.get('status') != 'completed' or not old(full, cutoff):
            continue
        if not dry:
            request(root + '/actions/runs/' + str(run['id']), token, 'DELETE')
        counts['runs'] += 1

    print(json.dumps(counts, sort_keys=True))


if __name__ == '__main__':
    main()
