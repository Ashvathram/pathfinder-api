# main.py
from flask import Flask, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_cors import CORS
from werkzeug.security import generate_password_hash, check_password_hash
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity, JWTManager
import os

# --- App Configuration ---
app = Flask(__name__)
CORS(app)

# --- Database Configuration ---
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///app.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)
migrate = Migrate(app, db)

# --- JWT Configuration ---
app.config['JWT_SECRET_KEY'] = os.environ.get('JWT_SECRET_KEY', 'super-secret-key-for-dev-2') 
jwt = JWTManager(app)

# --- Database Models ---
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    histories = db.relationship('History', backref='user', lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class History(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    grid_state = db.Column(db.JSON, nullable=False)
    path_data = db.Column(db.JSON, nullable=False)
    # Store a base64 encoded string of the grid image
    grid_thumbnail = db.Column(db.Text, nullable=True) 
    timestamp = db.Column(db.DateTime, server_default=db.func.now())

# --- API Endpoints ---
@app.route('/register', methods=['POST'])
def register():
    data = request.get_json()
    username = data.get('username')
    email = data.get('email')
    password = data.get('password')

    if not username or not email or not password:
        return jsonify({"msg": "Username, email, and password are required"}), 400
    if User.query.filter_by(username=username).first():
        return jsonify({"msg": "Username already taken"}), 409
    if User.query.filter_by(email=email).first():
        return jsonify({"msg": "Email already registered"}), 409

    new_user = User(username=username, email=email)
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.commit()

    return jsonify({"msg": "User created successfully"}), 201

@app.route('/login', methods=['POST'])
def login():
    data = request.get_json()
    username = data.get('username')
    password = data.get('password')
    user = User.query.filter_by(username=username).first()

    if user and user.check_password(password):
        access_token = create_access_token(identity=user.id)
        return jsonify(access_token=access_token)
    
    return jsonify({"msg": "Bad username or password"}), 401

@app.route('/api/history', methods=['POST'])
@jwt_required()
def save_history():
    current_user_id = get_jwt_identity()
    data = request.get_json()
    
    if not data or 'grid_state' not in data or 'path_data' not in data:
        return jsonify({"msg": "Missing grid or path data"}), 400

    new_history = History(
        user_id=current_user_id,
        grid_state=data['grid_state'],
        path_data=data['path_data'],
        grid_thumbnail=data.get('grid_thumbnail') # Get thumbnail if provided
    )
    db.session.add(new_history)
    db.session.commit()
    
    return jsonify({"msg": "History saved successfully", "id": new_history.id}), 201

@app.route('/api/history', methods=['GET'])
@jwt_required()
def get_history_list():
    current_user_id = get_jwt_identity()
    histories = History.query.filter_by(user_id=current_user_id).order_by(History.timestamp.desc()).all()
    
    history_list = [
        {
            "id": h.id, 
            "timestamp": h.timestamp.isoformat(),
            "thumbnail": h.grid_thumbnail,
            "path_length": h.path_data.get('path_length', 'N/A'),
            "time_taken": h.path_data.get('time_taken', 'N/A')
        } for h in histories
    ]
    return jsonify(history_list)

@app.route('/api/history/<int:history_id>', methods=['GET'])
@jwt_required()
def get_history_detail(history_id):
    current_user_id = get_jwt_identity()
    history_item = History.query.get(history_id)

    if not history_item:
        return jsonify({"msg": "History not found"}), 404
    if history_item.user_id != current_user_id:
        return jsonify({"msg": "Unauthorized"}), 403

    return jsonify({
        "id": history_item.id,
        "timestamp": history_item.timestamp.isoformat(),
        "grid_state": history_item.grid_state,
        "path_data": history_item.path_data
    })

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5001))
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=port, debug=True)
