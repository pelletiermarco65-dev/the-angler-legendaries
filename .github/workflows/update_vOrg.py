#!/usr/bin/env python3
"""Accumulate recent community catches, without claiming an official rotation."""
import html
import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

RESERVES = {
    'Golden Ridge Reserve': ['Big Larry', 'Goldstein', 'Sidewinder'],
    'Trollsporet Nature Reserve': ['Kalle Paul the Dominator', 'Speilfinne', 'Store Henrik'],
    'Aguas Claras Municipio': ['Alejandro Magno', 'El Matador', 'La Mostrenca'],
    'Izilo Zasendulo': ['Grootslang', 'Karoo Mermaid', 'Mamlambo'],
    'Kamuibetsu National Park': ['Amemasu', 'Goto the Immortal', 'Koi no Takinobori'],
}
URL = 'https://hub.theangler.org/'
HISTORY = Path('captures_vOrg.json')
OUTPUT = Path('rotation_vOrg.json')
LINK = re.compile(r'<a\b[^>]*href=["\'](https://hub\.theangler\.org/catch/[^"\']+)["\'][^>]*>', re.I)
ENTRY = re.compile(r'(?P<fish>.*?) Legendary by (?P<angler>.*?) in (?P<reserve>.*?) (?P<date>\d{4}-\d{2}-\d{2} \d{2}:\d{2}) UTC')


def rotation_window(now):
    local = now.astimezone(ZoneInfo('America/Toronto'))
    last_thursday = (local - timedelta(days=(local.weekday()-3) % 7)).date()
    start_local = datetime(last_thursday.year, last_thursday.month, last_thursday.day,
                           tzinfo=ZoneInfo('America/Toronto'))
    next_thursday = last_thursday + timedelta(days=7)
    end_local = datetime(next_thursday.year, next_thursday.month, next_thursday.day,
                         tzinfo=ZoneInfo('America/Toronto'))
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def fetch_catches():
    request = urllib.request.Request(URL, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f'HTTP {response.status}')
        page = response.read().decode('utf-8', errors='replace')
    links = list(LINK.finditer(page))
    records = []
    for i, match in enumerate(links):
        end = links[i+1].start() if i+1 < len(links) else min(len(page), match.end()+2500)
        fragment = page[match.end():end]
        text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', fragment))).strip()
        found = ENTRY.search(text)
        if not found:
            continue
        item = found.groupdict()
        if item['reserve'] not in RESERVES or item['fish'] not in RESERVES[item['reserve']]:
            continue
        stamp = datetime.strptime(item.pop('date'), '%Y-%m-%d %H:%M').replace(tzinfo=timezone.utc)
        item['date_utc'] = stamp.isoformat()
        item['url'] = html.unescape(match.group(1))
        records.append(item)
    return records


def main():
    now = datetime.now(timezone.utc)
    start, end = rotation_window(now)
    # A network error must fail the workflow, never replace a good JSON with emptiness.
    incoming = fetch_catches()
    if HISTORY.exists():
        old = json.loads(HISTORY.read_text(encoding='utf-8'))
        saved = old.get('captures', []) if isinstance(old, dict) else []
    else:
        saved = []
    by_url = {}
    for item in saved + incoming:
        if not isinstance(item, dict) or not item.get('url') or not item.get('date_utc'):
            continue
        try:
            stamp = datetime.fromisoformat(item['date_utc'].replace('Z', '+00:00'))
        except ValueError:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if start <= stamp < end and stamp <= now and item.get('fish') in RESERVES.get(item.get('reserve'), []):
            by_url[item['url']] = item
    retained = sorted(by_url.values(), key=lambda x: x['date_utc'], reverse=True)
    HISTORY.write_text(json.dumps({'window_start_utc':start.isoformat(), 'window_end_utc':end.isoformat(),
                                   'updated_at_utc':now.isoformat(), 'captures':retained}, ensure_ascii=False, indent=2), encoding='utf-8')
    results = []
    for reserve in RESERVES:
        found = [x for x in retained if x['reserve'] == reserve]
        names = sorted(set(x['fish'] for x in found))
        status = 'probable' if len(names) == 1 else 'conflict' if len(names) > 1 else 'pending'
        results.append({'reserve':reserve, 'candidate':names[0] if len(names) == 1 else None,
                        'candidates':names, 'status':status, 'captures':found})
        print(reserve, status, names, 'captures:', len(found))
    output = {'generated_at_utc':now.isoformat(), 'source':URL,
              'rotation_start_utc':start.isoformat(), 'rotation_end_utc':end.isoformat(),
              'status':'community_evidence_only', 'reset_time_verified':False,
              'note':'Fenêtre provisoire jeudi minuit heure de Laval. Captures communautaires, jamais confirmation officielle.',
              'reserves':results}
    OUTPUT.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Nouvelles captures visibles:',len(incoming),'Captures conservées:',len(retained))

if __name__ == '__main__':
    main()
