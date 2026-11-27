"""Audit every tracked or unignored candidate file without printing secret values."""
import json
import re
import subprocess
from pathlib import Path


def audit():
    names = subprocess.check_output(['git', 'ls-files', '--cached', '--others', '--exclude-standard', '-z']).decode().split('\0')
    paths = sorted({Path(n) for n in names if n and Path(n).is_file()})
    findings = []
    for path in paths:
        if path.name.startswith('.env') and path.name != '.env.example':
            findings.append({'file': str(path), 'kind': 'environment file'})
        try:
            text = path.read_text()
        except (UnicodeError, OSError):
            continue
        patterns = {
            'personal absolute path': r'/Users/' + 'leo',
            'API key': r'\bsk-[A-Za-z0-9_-]{20,}',
            'Bearer credential': r'Bearer\s+[A-Za-z0-9_.-]{16,}',
            'assigned API credential': r'OPENAI_API_KEY\s*=\s*["\x27]?([A-Za-z0-9_-]{8,})',
        }
        for kind, pattern in patterns.items():
            for match in re.finditer(pattern, text):
                if kind == 'assigned API credential' and match.group(1) == 'your-api-key-here':
                    continue
                findings.append({'file': str(path), 'kind': kind})
    largest = sorted(paths, key=lambda p: p.stat().st_size, reverse=True)[:10]
    result = {'leaks': findings, 'files_scanned': len(paths), 'largest_files': [{'path': str(p), 'bytes': p.stat().st_size} for p in largest], 'over_25_MB': [str(p) for p in paths if p.stat().st_size > 25 * 1024**2], 'over_50_MB': [str(p) for p in paths if p.stat().st_size > 50 * 1024**2], 'showcase_exists': Path('runs/icml2025_steering_plm/showcase.html').is_file()}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return bool(findings or result['over_50_MB'])


if __name__ == '__main__':
    raise SystemExit(audit())
