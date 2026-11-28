#!/usr/bin/env bash
# scripts/demo-song.sh — add one song play to Sam's memory, as if it played somewhere yesterday, for a demo.
#
#   scripts/demo-song.sh "Phir Se Ud Chala" "Mohit Chauhan" "Red Fort" "New Delhi" 28.6562 77.2410 [HH:MM]
#
# Goes into the song log of the account that played music through Sam most recently (server/var/taste on the HPC),
# or of SAM_USER=<the app's account id> when that is set.
# Real plays are kept by themselves; this is only for a place you were at before the feature existed.
# Undo: say "sab bhool jao" to Sam (forgets everything), or delete that play from the JSON file.
set -euo pipefail
cd "$(dirname "$0")/.."
[ $# -ge 6 ] || { sed -n 2,8p "$0"; exit 1; }
args=$(printf '%q ' "$@")
scripts/hpc.sh "cd server && SAM_USER=${SAM_USER:-} uv run python - $args <<'EOF'
import json, sys
from datetime import datetime, timedelta
from pathlib import Path
from sam.taste import part_of_day
title, artist, place, town, lat, lng = sys.argv[1:7]
hh, mm = (sys.argv[7] if len(sys.argv) > 7 else '16:30').split(':')
when = (datetime.now() - timedelta(days=1)).replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
import os
from sam.taste import Taste
user = os.environ.get('SAM_USER')
if user:
    f = Taste(Path('var/taste'))._file(user)
else:
    files = sorted(Path('var/taste').glob('*.json'), key=lambda f: f.stat().st_mtime)
    if not files:
        sys.exit('no account has played music through Sam yet: play one song with Sam first, or set SAM_USER')
    f = files[-1]
f.parent.mkdir(parents=True, exist_ok=True)
plays = json.loads(f.read_text()) if f.exists() else []
plays.append({'title': title, 'artist': artist, 'trip': 'demo', 'part': part_of_day(when), 'with': [],
              'on': when.isoformat(timespec='minutes'), 'at': [round(float(lat), 4), round(float(lng), 4)],
              'town': town, 'place': place, 'stopped': True})
plays.sort(key=lambda p: p.get('on') or '')
f.write_text(json.dumps(plays, ensure_ascii=False))
print(f'kept: \"{title}\" by {artist} at {place}, {town}, {when:%a %d %b %H:%M} ({f.name}, {len(plays)} plays)')
EOF"
