"""API de salas para Cooper's Bets (Flask en Vercel).

El navegador de cada jugador simula la carrera con la MISMA semilla, así que el
servidor solo guarda: jugadores, apuestas, modo, semilla y el momento de salida.
Estado en Upstash Redis (integración de Vercel). Sin variables de entorno usa
memoria (solo para desarrollo local).
"""
import json, os, random, time
from flask import Flask, jsonify, request

app = Flask(__name__)

MODES = {'queso', 'horses', 'boxing', 'cars', 'ducks', 'sumo', 'wheel', 'futbol', 'baloncesto', 'waiters', 'balonmano', 'padel', 'marbles'}
TTL = 6 * 3600
AWAY_MS = 20000
MAX_PLAYERS = 8
LETTERS = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'

_url = os.environ.get('KV_REST_API_URL') or os.environ.get('UPSTASH_REDIS_REST_URL')
_tok = os.environ.get('KV_REST_API_TOKEN') or os.environ.get('UPSTASH_REDIS_REST_TOKEN')
if _url and _tok:
    from upstash_redis import Redis
    _r = Redis(url=_url, token=_tok)
    def _get(k):
        v = _r.get(k)
        return json.loads(v) if isinstance(v, str) else v
    def _set(k, v):
        _r.set(k, json.dumps(v), ex=TTL)
else:
    _mem = {}
    def _get(k):
        e = _mem.get(k)
        return e[1] if e and e[0] > time.time() else None
    def _set(k, v):
        _mem[k] = (time.time() + TTL, v)

def now():
    return int(time.time() * 1000)

def err(msg, code=400):
    return jsonify(error=msg), code

def load(code):
    room = _get('room:' + code.upper())
    return room

def save(room):
    _set('room:' + room['code'], room)

def public(room):
    t = now()
    out = {k: room[k] for k in ('code', 'mode', 'seed', 'round', 'phase', 'startAt', 'host', 'last')}
    out['players'] = [dict(p, away=(t - p['seen'] > AWAY_MS)) for p in room['players']]
    for p in out['players']:
        p.pop('seen', None)
    out['unit'] = room.get('unit', 'monedas')
    out['now'] = t
    return out

def find(room, pid):
    return next((p for p in room['players'] if p['id'] == pid), None)

def clean_name(n):
    n = (n or '').strip()[:14]
    return n or 'Jugador'

def new_player(pid, name, n):
    return {'id': pid, 'name': clean_name(name) if name else 'Jugador %d' % (n + 1), 'bank': 100, 'drunk': 0, 'given': 0, 'pick': None, 'stake': 10, 'seen': now()}

def new_seed():
    return random.randint(1, 2**31 - 1)

def ensure_host(room, pid=None):
    t = now()
    h = find(room, room['host'])
    if h is None or (t - h['seen'] > AWAY_MS):
        alive = [p for p in room['players'] if t - p['seen'] <= AWAY_MS]
        if pid and find(room, pid) in alive and (pid != room['host']):
            alive.sort(key=lambda p: (p['id'] != pid))
        if alive:
            room['host'] = alive[0]['id']

def body():
    return request.get_json(silent=True) or {}

def need_host(room, pid):
    if room['host'] != pid:
        return err('Solo el anfitrión puede hacer eso.', 403)

@app.post('/api/rooms')
def create():
    b = body(); pid = str(b.get('pid') or '')[:20]
    if not pid:
        return err('Falta pid.')
    for _ in range(20):
        code = ''.join(random.choice(LETTERS) for _ in range(4))
        if not load(code):
            break
    room = {'code': code, 'mode': 'queso', 'unit': 'monedas', 'seed': new_seed(), 'round': 1, 'phase': 'bet', 'startAt': 0, 'host': pid, 'last': None,
            'players': [new_player(pid, b.get('name'), 0)]}
    save(room)
    return jsonify(public(room))

@app.post('/api/rooms/<code>/join')
def join(code):
    b = body(); pid = str(b.get('pid') or '')[:20]
    room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    p = find(room, pid)
    if p:
        p['seen'] = now()
        if b.get('name'):
            p['name'] = clean_name(b['name'])
    else:
        if len(room['players']) >= MAX_PLAYERS:
            return err('La sala está llena (máx. %d).' % MAX_PLAYERS)
        room['players'].append(new_player(pid, b.get('name'), len(room['players'])))
    ensure_host(room)
    save(room)
    return jsonify(public(room))

@app.get('/api/rooms/<code>')
def poll(code):
    room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    pid = request.args.get('pid', '')
    p = find(room, pid)
    if p:
        was = now() - p['seen'] > AWAY_MS
        p['seen'] = now()
        before = room['host']
        ensure_host(room, pid)
        save(room)
    return jsonify(public(room))

@app.post('/api/rooms/<code>/bet')
def bet(code):
    b = body(); room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    p = find(room, str(b.get('pid')))
    if not p:
        return err('No estás en la sala.', 403)
    p['seen'] = now()
    if b.get('name'):
        p['name'] = clean_name(b['name'])
    if room['phase'] == 'bet':
        pick = b.get('pick')
        p['pick'] = int(pick) if isinstance(pick, int) and 0 <= pick < 8 else None
        try:
            cap = 5 if room.get('unit') == 'tragos' else int(p['bank'])
            p['stake'] = max(1, min(cap, int(b.get('stake', p['stake']))))
        except (TypeError, ValueError):
            pass
    save(room)
    return jsonify(public(room))

@app.post('/api/rooms/<code>/mode')
def mode(code):
    b = body(); room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    bad = need_host(room, b.get('pid'))
    if bad: return bad
    if room['phase'] != 'bet' or b.get('mode') not in MODES:
        return err('No se puede cambiar el modo ahora.')
    room['mode'] = b['mode']; room['seed'] = new_seed()
    for p in room['players']:
        p['pick'] = None
    save(room)
    return jsonify(public(room))

@app.post('/api/rooms/<code>/unit')
def unit(code):
    b = body(); room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    bad = need_host(room, b.get('pid'))
    if bad: return bad
    if room['phase'] != 'bet' or b.get('unit') not in ('monedas', 'tragos'):
        return err('No se puede cambiar ahora.')
    room['unit'] = b['unit']
    for p in room['players']:
        p['stake'] = max(1, min(p['stake'], 5)) if b['unit'] == 'tragos' else max(1, min(p['stake'], int(p['bank'])))
    save(room)
    return jsonify(public(room))

@app.post('/api/rooms/<code>/start')
def start(code):
    b = body(); room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    bad = need_host(room, b.get('pid'))
    if bad: return bad
    if room['phase'] != 'bet':
        return err('La ronda ya empezó.')
    t = now(); live = [p for p in room['players'] if p['bank'] >= 1 and t - p['seen'] <= AWAY_MS]
    if not live:
        return err('No hay jugadores con monedas.')
    for p in live:
        if p['pick'] is None:
            return err('%s no ha elegido todavía.' % p['name'])
    room['phase'] = 'race'; room['startAt'] = t + 2000
    save(room)
    return jsonify(public(room))

@app.post('/api/rooms/<code>/result')
def result(code):
    b = body(); room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    bad = need_host(room, b.get('pid'))
    if bad: return bad
    if room['phase'] != 'race':
        return jsonify(public(room))
    try:
        w = int(b['winner']); odds = max(1.01, min(40.0, float(b['odds'])))
    except (KeyError, TypeError, ValueError):
        return err('Resultado no válido.')
    res = []
    drinks = room.get('unit') == 'tragos'
    for p in room['players']:
        if p['bank'] >= 1 and p['pick'] is not None:
            if drinks:
                delta = max(1, round(p['stake'] * (odds - 1))) if p['pick'] == w else -p['stake']
                if delta > 0: p['given'] = p.get('given', 0) + delta
                else: p['drunk'] = p.get('drunk', 0) - delta
            else:
                delta = round(p['stake'] * (odds - 1)) if p['pick'] == w else -p['stake']
                p['bank'] = max(0, p['bank'] + delta)
            res.append({'id': p['id'], 'delta': delta})
    room['last'] = {'winner': w, 'odds': odds, 'res': res}
    room['phase'] = 'done'
    save(room)
    return jsonify(public(room))

def _next_round(room, reset=False):
    room['round'] = 1 if reset else room['round'] + 1
    room['seed'] = new_seed(); room['phase'] = 'bet'; room['startAt'] = 0
    for p in room['players']:
        if reset:
            p['bank'] = 100; p['stake'] = 10; p['drunk'] = 0; p['given'] = 0
        p['pick'] = None
        p['stake'] = max(1, min(p['stake'], 5 if room.get('unit') == 'tragos' else int(p['bank']))) if p['bank'] >= 1 else 1

@app.post('/api/rooms/<code>/next')
def nxt(code):
    b = body(); room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    bad = need_host(room, b.get('pid'))
    if bad: return bad
    if room['phase'] == 'done':
        _next_round(room, reset=all(p['bank'] < 1 for p in room['players']))
        save(room)
    return jsonify(public(room))

@app.post('/api/rooms/<code>/reset')
def reset(code):
    b = body(); room = load(code)
    if not room:
        return err('Esa sala no existe.', 404)
    bad = need_host(room, b.get('pid'))
    if bad: return bad
    _next_round(room, reset=True)
    save(room)
    return jsonify(public(room))

@app.get('/api/health')
def health():
    return jsonify(ok=True)
