"""
TypeBattle — Typing Speed Battle Platform
Ishga tushurish: python app.py
O'rnatish: pip install flask flask-socketio flask-sqlalchemy
"""

from flask import Flask, request, jsonify, session, send_from_directory
from flask_socketio import SocketIO, emit, join_room
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
import random, string, time, os
from datetime import datetime

app = Flask(__name__, static_folder='static')
app.secret_key = 'typebattle-secret-2024'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///typebattle.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
socketio = SocketIO(app, cors_allowed_origins="*", async_mode='threading')

# ─── MODELS ────────────────────────────────────────────────────────────

class User(db.Model):
    id            = db.Column(db.String(6), primary_key=True)
    username      = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    total_races   = db.Column(db.Integer, default=0)
    wins          = db.Column(db.Integer, default=0)
    best_wpm      = db.Column(db.Float, default=0)
    avg_wpm       = db.Column(db.Float, default=0)
    created_at    = db.Column(db.DateTime, default=datetime.utcnow)

class Race(db.Model):
    id          = db.Column(db.Integer, primary_key=True)
    room_id     = db.Column(db.String(10))
    player1_id  = db.Column(db.String(6))
    player2_id  = db.Column(db.String(6))
    winner_id   = db.Column(db.String(6))
    player1_wpm = db.Column(db.Float, default=0)
    player2_wpm = db.Column(db.Float, default=0)
    player1_acc = db.Column(db.Float, default=0)
    player2_acc = db.Column(db.Float, default=0)
    text_used   = db.Column(db.Text)
    created_at  = db.Column(db.DateTime, default=datetime.utcnow)

# ─── TYPING TEXTS ──────────────────────────────────────────────────────

TEXTS = [
    "The quick brown fox jumps over the lazy dog and runs deep into the misty forest.",
    "Programming is not about what you know but about what you can figure out under pressure.",
    "Speed and accuracy together define a great typist. Practice every day and improve.",
    "The journey of a thousand miles begins with a single step taken with courage and hope.",
    "Technology brings people together and changes the world one small innovation at a time.",
    "In the depths of winter I finally learned that within me there lay an invincible summer.",
    "She sells seashells by the seashore where the waves crash softly on the sandy beach.",
    "An investment in knowledge always pays the best interest of all possible investments.",
    "The only way to do great work is to love what you do and never stop learning new things.",
    "Success is not final failure is not fatal it is the courage to continue that truly counts.",
    "Two roads diverged in a yellow wood and I took the one less traveled and that made all the difference.",
    "Computer science is the study of problems and the solutions that come from the thinking process.",
    "It does not matter how slowly you go as long as you do not stop moving forward with purpose.",
    "Hard work beats talent when talent does not work hard enough to reach its full potential.",
    "Every expert was once a beginner who simply refused to give up when things got difficult.",
]

# ─── STATE ─────────────────────────────────────────────────────────────

rooms       = {}   # room_id -> room_data
user_sids   = {}   # uid -> socket_sid

# ─── AUTH ROUTES ───────────────────────────────────────────────────────

@app.route('/api/register', methods=['POST'])
def register():
    d = request.json or {}
    username = d.get('username', '').strip()
    password = d.get('password', '').strip()
    if not username or not password:
        return jsonify({'error': 'Username va parol kiritish shart'}), 400
    if len(username) < 3:
        return jsonify({'error': 'Username kamida 3 ta harf bolishi kerak'}), 400
    if len(password) < 4:
        return jsonify({'error': 'Parol kamida 4 ta belgi bolishi kerak'}), 400
    if User.query.filter_by(username=username).first():
        return jsonify({'error': 'Bu username allaqachon band'}), 400
    uid = _gen_id()
    user = User(id=uid, username=username, password_hash=generate_password_hash(password))
    db.session.add(user)
    db.session.commit()
    session['user_id'] = uid
    return jsonify({'id': uid, 'username': username})

@app.route('/api/login', methods=['POST'])
def login():
    d = request.json or {}
    user = User.query.filter_by(username=d.get('username', '')).first()
    if not user or not check_password_hash(user.password_hash, d.get('password', '')):
        return jsonify({'error': "Username yoki parol noto'g'ri"}), 401
    session['user_id'] = user.id
    return jsonify({'id': user.id, 'username': user.username})

@app.route('/api/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'ok': True})

@app.route('/api/me')
def me():
    uid = session.get('user_id')
    if not uid:
        return jsonify({'error': 'Kirish talab etiladi'}), 401
    u = User.query.get(uid)
    if not u:
        return jsonify({'error': 'Topilmadi'}), 404
    return jsonify({'id': u.id, 'username': u.username, 'total_races': u.total_races,
                    'wins': u.wins, 'best_wpm': round(u.best_wpm, 1), 'avg_wpm': round(u.avg_wpm, 1)})

@app.route('/api/user/<uid>')
def get_user(uid):
    u = User.query.get(uid.upper())
    if not u:
        return jsonify({'error': 'Foydalanuvchi topilmadi'}), 404
    return jsonify({'id': u.id, 'username': u.username, 'total_races': u.total_races,
                    'wins': u.wins, 'best_wpm': round(u.best_wpm, 1), 'avg_wpm': round(u.avg_wpm, 1)})

@app.route('/api/leaderboard')
def leaderboard():
    users = User.query.order_by(User.best_wpm.desc()).limit(10).all()
    return jsonify([{'rank': i+1, 'id': u.id, 'username': u.username,
                     'best_wpm': round(u.best_wpm, 1), 'wins': u.wins,
                     'total_races': u.total_races} for i, u in enumerate(users)])

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')

# ─── SOCKET EVENTS ─────────────────────────────────────────────────────

@socketio.on('connect')
def on_connect():
    uid = session.get('user_id')
    if uid:
        user_sids[uid] = request.sid
        u = User.query.get(uid)
        if u:
            emit('me', {'id': uid, 'username': u.username, 'best_wpm': round(u.best_wpm,1),
                        'wins': u.wins, 'total_races': u.total_races, 'avg_wpm': round(u.avg_wpm,1)})

@socketio.on('disconnect')
def on_disconnect():
    uid = session.get('user_id')
    if uid and uid in user_sids:
        del user_sids[uid]

@socketio.on('challenge')
def on_challenge(data):
    my_id  = session.get('user_id')
    opp_id = data.get('opponent_id', '').strip().upper()
    if not my_id:
        return emit('err', {'msg': 'Avval login qiling'})
    if my_id == opp_id:
        return emit('err', {'msg': "O'zingizga challenge yubora olmaysiz"})
    opp = User.query.get(opp_id)
    if not opp:
        return emit('err', {'msg': f'ID {opp_id} topilmadi'})
    me = User.query.get(my_id)
    opp_sid = user_sids.get(opp_id)
    if not opp_sid:
        return emit('err', {'msg': f'{opp.username} hozir online emas'})

    room_id = ''.join(random.choices(string.ascii_lowercase + string.digits, k=8))
    rooms[room_id] = {
        'players':    {my_id: {'sid': request.sid, 'finished': False},
                       opp_id: {'sid': opp_sid, 'finished': False}},
        'text':       random.choice(TEXTS),
        'started':    False,
        'start_time': None,
        'results':    {}
    }
    join_room(room_id)
    emit('challenge_sent', {'room_id': room_id, 'opponent_name': opp.username})
    socketio.emit('incoming_challenge', {
        'room_id':        room_id,
        'challenger_id':  my_id,
        'challenger_name': me.username
    }, to=opp_sid)

@socketio.on('accept_challenge')
def on_accept(data):
    uid     = session.get('user_id')
    room_id = data.get('room_id')
    if not uid or not room_id or room_id not in rooms:
        return emit('err', {'msg': 'Xona topilmadi'})
    room = rooms[room_id]
    if uid not in room['players']:
        return emit('err', {'msg': 'Siz bu jangga taklif qilinmagan'})

    join_room(room_id)

    unames = {}
    for pid in room['players']:
        u = User.query.get(pid)
        if u:
            unames[pid] = {'username': u.username, 'best_wpm': round(u.best_wpm, 1),
                           'wins': u.wins, 'total_races': u.total_races}

    socketio.emit('battle_ready', {
        'room_id': room_id,
        'text':    room['text'],
        'players': unames
    }, to=room_id)

    def countdown():
        for c in [3, 2, 1]:
            socketio.sleep(1)
            socketio.emit('countdown', {'count': c}, to=room_id)
        socketio.sleep(1)
        room['started']    = True
        room['start_time'] = time.time()
        socketio.emit('go', {}, to=room_id)

    socketio.start_background_task(countdown)

@socketio.on('decline_challenge')
def on_decline(data):
    room_id = data.get('room_id')
    if room_id in rooms:
        socketio.emit('challenge_declined', {}, to=room_id)
        del rooms[room_id]

@socketio.on('progress')
def on_progress(data):
    uid     = session.get('user_id')
    room_id = data.get('room_id')
    if not uid or not room_id or room_id not in rooms:
        return
    emit('opp_progress', {'pid': uid, 'pct': data.get('pct', 0), 'wpm': data.get('wpm', 0)},
         to=room_id, include_self=False)

@socketio.on('finished')
def on_finished(data):
    uid     = session.get('user_id')
    room_id = data.get('room_id')
    if not uid or not room_id or room_id not in rooms:
        return
    room = rooms[room_id]
    if not room['started'] or room['players'].get(uid, {}).get('finished'):
        return
    elapsed = time.time() - room['start_time']
    room['results'][uid] = {
        'wpm':      round(data.get('wpm', 0), 1),
        'accuracy': round(data.get('accuracy', 100), 1),
        'time':     round(elapsed, 2)
    }
    room['players'][uid]['finished'] = True
    emit('opp_finished', {'pid': uid, 'wpm': room['results'][uid]['wpm']},
         to=room_id, include_self=False)
    if all(p['finished'] for p in room['players'].values()):
        _finish_race(room_id)

@socketio.on('force_finish')
def on_force(data):
    uid     = session.get('user_id')
    room_id = data.get('room_id')
    if not uid or not room_id or room_id not in rooms:
        return
    room = rooms[room_id]
    if not room['started']:
        return
    elapsed = time.time() - room['start_time']
    if uid not in room['results']:
        room['results'][uid] = {
            'wpm':      round(data.get('wpm', 0), 1),
            'accuracy': round(data.get('accuracy', 0), 1),
            'time':     round(elapsed, 2)
        }
    room['players'][uid]['finished'] = True
    if all(p['finished'] for p in room['players'].values()):
        _finish_race(room_id)

def _finish_race(room_id):
    room = rooms[room_id]
    pids = list(room['players'].keys())
    res  = [room['results'].get(p, {'wpm': 0, 'accuracy': 0, 'time': 999}) for p in pids]

    if res[0]['wpm'] != res[1]['wpm']:
        winner_id = pids[0] if res[0]['wpm'] > res[1]['wpm'] else pids[1]
    else:
        winner_id = pids[0] if res[0]['time'] <= res[1]['time'] else pids[1]

    users = [User.query.get(p) for p in pids]
    for i, (u, pid, r) in enumerate(zip(users, pids, res)):
        if u:
            u.total_races += 1
            if pid == winner_id:
                u.wins += 1
            if r['wpm'] > u.best_wpm:
                u.best_wpm = r['wpm']
            n = u.total_races
            u.avg_wpm = ((u.avg_wpm * (n - 1)) + r['wpm']) / n
    db.session.commit()

    race = Race(room_id=room_id, player1_id=pids[0], player2_id=pids[1],
                winner_id=winner_id,
                player1_wpm=res[0]['wpm'], player2_wpm=res[1]['wpm'],
                player1_acc=res[0]['accuracy'], player2_acc=res[1]['accuracy'],
                text_used=room['text'])
    db.session.add(race)
    db.session.commit()

    winner_user = User.query.get(winner_id)
    results_out = {pid: {**r, 'username': (User.query.get(pid).username if User.query.get(pid) else '?')}
                   for pid, r in zip(pids, res)}

    socketio.emit('race_over', {
        'winner_id':   winner_id,
        'winner_name': winner_user.username if winner_user else '?',
        'results':     results_out
    }, to=room_id)

    if room_id in rooms:
        del rooms[room_id]

def _gen_id():
    while True:
        uid = ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
        if not User.query.get(uid):
            return uid

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    print("\n🚀 TypeBattle ishga tushdi!")
    print("🌐 http://localhost:5000 da oching\n")
    socketio.run(app, debug=True, host='0.0.0.0', port=5000)