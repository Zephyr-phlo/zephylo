#!/usr/bin/env python3
"""Export an offline, subpath-safe Studio demo; no external evidence roots."""
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from zephylo.pipeline.llm_client import RECOMMENDED_MODELS
from zephylo.spaces.manager import SPACE_CONFIGS, SpaceManager
from zephylo.web import registry


def main():
    destination = ROOT / 'docs'
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir()
    (destination / '.nojekyll').touch()
    for name in ('index.html', 'style.css', 'app.js'):
        shutil.copy2(ROOT / 'src/zephylo/web/static' / name, destination / name)
    index = destination / 'index.html'
    index.write_text(index.read_text().replace('<script src=', '<script>window.STATIC_MODE=true;</script><script src='))
    rid = 'icml2025_steering_plm'
    source = ROOT / 'runs' / rid
    target = destination / 'files' / rid
    # Keep evidence files, original figures and rendered outputs, omit audio intermediates.
    for path in sorted(source.rglob('*')):
        if not path.is_file() or path.is_symlink():
            continue
        rel = path.relative_to(source)
        include = (path.suffix in ('.json', '.md', '.srt') or
                   rel.parts[0] in ('slides', 'figures', 'web') or
                   rel.as_posix() in ('poster/poster_4k.png', 'video/video_sheet.png') or
                   (rel.as_posix() == 'video/presentation.mp4' and path.stat().st_size < 15 * 1024**2))
        if include and not any(part.startswith('.') for part in rel.parts):
            out = target / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, out)
    # Project the copied inventory so every advertised file actually exists.
    run = {'id': rid, 'title': 'Steering Protein Language Models', 'accent': '#0F766E', 'roots': {'run': target}}
    def save(name, value):
        path = destination / 'api' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(value, ensure_ascii=False, indent=2)
        text = text.replace(str(ROOT) + '/', '')
        path.write_text(text + '\n')
    save('runs.json', [registry.public(run)])
    save('nodes/' + rid + '.json', registry.nodes(run))
    save('rsi.json', registry.rsi())
    spaces = SpaceManager()
    summaries = []
    for modality in SPACE_CONFIGS:
        payload = spaces.payload(modality)
        payload['showcase'] = [item for item in payload['showcase'] if item['run_id'] == rid]
        save(f'spaces/{modality}.json', payload)
        summaries.append(
            payload['config']
            | {
                'template_count': len(payload['templates']),
                'showcase_count': len(payload['showcase']),
                'active_rsi_generation': payload['rsi']['generation'],
                'spatial_clean_rate': payload['rsi']['spatial_clean_rate'],
            }
        )
    save('spaces.json', summaries)
    save(
        'brain_settings.json',
        {
            'provider': 'openai',
            'effective_provider': 'offline',
            'rsi_provider': 'follow_main',
            'effective_rsi_provider': 'offline',
            'base_url': 'https://api.openai.com/v1',
            'has_api_key': False,
            'api_key_masked': '',
            'model': 'gpt-4o',
            'vision_model': '',
            'rsi_model': '',
            'codex_model': '',
            'antigravity_model': 'gemini-4-neon',
            'antigravity_thinking': 'medium',
            'detected_bridges': {
                'codex_cli': False,
                'antigravity_sdk': False,
                'antigravity_cli': False,
            },
            'recommended_models': list(RECOMMENDED_MODELS),
        },
    )
    print(f'Exported {sum(p.stat().st_size for p in destination.rglob("*") if p.is_file()) / 1024**2:.2f} MiB to docs/')


if __name__ == '__main__':
    main()
