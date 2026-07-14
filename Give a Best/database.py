from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class User(db.Model):
    __tablename__ = 'users'
    user_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    email = db.Column(db.String(255), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    subscription_tier = db.Column(db.String(20), default='Free')
    max_connections = db.Column(db.Integer, default=999)
    is_verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)
    ai_tone = db.Column(db.String(50), default='Professional')
    custom_ai_prompt = db.Column(db.Text, default='')
    email_notifications = db.Column(db.Boolean, default=True)
    channels = db.relationship('ConnectedChannel', backref='user', lazy=True, cascade='all, delete-orphan')
    reviews = db.relationship('Review', backref='user', lazy=True, cascade='all, delete-orphan')

    def to_dict(self):
        return {
            'user_id': self.user_id,
            'email': self.email,
            'subscription_tier': self.subscription_tier,
            'max_connections': self.max_connections if self.max_connections != float('inf') else -1,
            'is_verified': self.is_verified,
            'ai_tone': self.ai_tone,
            'email_notifications': self.email_notifications
        }

class ConnectedChannel(db.Model):
    __tablename__ = 'connected_channels'
    channel_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False, index=True)
    platform_name = db.Column(db.String(50), nullable=False)
    platform_account_id = db.Column(db.String(255))
    business_name = db.Column(db.String(255))
    access_token = db.Column(db.String(512))
    refresh_token = db.Column(db.String(512))
    is_active = db.Column(db.Boolean, default=True)
    connected_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_synced = db.Column(db.DateTime)

    def to_dict(self):
        return {
            'channel_id': self.channel_id,
            'platform_name': self.platform_name,
            'business_name': self.business_name,
            'is_active': self.is_active,
            'connected_at': self.connected_at.isoformat() if self.connected_at else None,
            'last_synced': self.last_synced.isoformat() if self.last_synced else None
        }

class Review(db.Model):
    __tablename__ = 'reviews'
    review_id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False, index=True)
    channel_id = db.Column(db.Integer, db.ForeignKey('connected_channels.channel_id'))
    platform_name = db.Column(db.String(50), nullable=False)
    reviewer_name = db.Column(db.String(255))
    review_text = db.Column(db.Text)
    rating = db.Column(db.Integer)
    review_date = db.Column(db.DateTime)
    ai_response = db.Column(db.Text)
    is_responded = db.Column(db.Boolean, default=False)
    is_read = db.Column(db.Boolean, default=False)
    tag = db.Column(db.String(50), default='General')
    priority_score = db.Column(db.Integer, default=0)
    sentiment = db.Column(db.String(20), default='neutral')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'review_id': self.review_id,
            'platform_name': self.platform_name,
            'reviewer_name': self.reviewer_name,
            'review_text': self.review_text,
            'rating': self.rating,
            'review_date': self.review_date.isoformat() if self.review_date else None,
            'ai_response': self.ai_response,
            'is_responded': self.is_responded,
            'is_read': self.is_read,
            'tag': self.tag,
            'priority_score': self.priority_score,
            'sentiment': self.sentiment,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }

class VerificationToken(db.Model):
    __tablename__ = 'verification_tokens'
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.user_id'), nullable=False)
    token = db.Column(db.String(255), unique=True, nullable=False)
    token_type = db.Column(db.String(20), default='email_verification')
    expires_at = db.Column(db.DateTime, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

def init_db():
    db.create_all()

    from sqlalchemy import inspect, text
    inspector = inspect(db.engine)

    existing_user_cols = [c['name'] for c in inspector.get_columns('users')]
    user_migrations = {
        'ai_tone': 'ALTER TABLE users ADD COLUMN ai_tone VARCHAR(50) DEFAULT \'Professional\'',
        'custom_ai_prompt': 'ALTER TABLE users ADD COLUMN custom_ai_prompt TEXT DEFAULT \'\'',
        'email_notifications': 'ALTER TABLE users ADD COLUMN email_notifications BOOLEAN DEFAULT 1',
    }
    for col, sql in user_migrations.items():
        if col not in existing_user_cols:
            db.session.execute(text(sql))

    existing_review_cols = [c['name'] for c in inspector.get_columns('reviews')]
    review_migrations = {
        'tag': 'ALTER TABLE reviews ADD COLUMN tag VARCHAR(50) DEFAULT \'General\'',
        'priority_score': 'ALTER TABLE reviews ADD COLUMN priority_score INTEGER DEFAULT 0',
        'sentiment': 'ALTER TABLE reviews ADD COLUMN sentiment VARCHAR(20) DEFAULT \'neutral\'',
    }
    for col, sql in review_migrations.items():
        if col not in existing_review_cols:
            db.session.execute(text(sql))

    db.session.commit()
