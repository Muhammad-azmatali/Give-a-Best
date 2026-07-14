import os
import re
import secrets
import requests as http_requests
from datetime import datetime, timedelta
from dotenv import load_dotenv
load_dotenv()

os.environ['OAUTHLIB_INSECURE_TRANSPORT'] = '1'

from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from requests_oauthlib import OAuth2Session
from database import db, User, ConnectedChannel, Review, VerificationToken, init_db
from utils.email_service import send_verification_email, send_password_reset_email
from utils.ai_engine import generate_ai_response, analyze_sentiment, compute_priority_score, auto_tag_review
from utils.captcha import generate_math_captcha, verify_math_captcha, generate_slider_captcha, verify_slider_captcha
from utils.oauth_handler import (
    initiate_google_auth, handle_google_auth_callback,
    initiate_facebook_auth, handle_facebook_auth_callback,
    exchange_for_long_lived_token,
    initiate_oauth, handle_oauth_callback
)
from utils.review_monitor import start_background_worker, sync_all_reviews

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'giveabest_secret_key_2026_fixed')
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///giveabest.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SESSION_COOKIE_SECURE'] = False
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_NAME'] = 'giveabest_session'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(hours=24)
app.config['SESSION_USE_SIGNER'] = True

db.init_app(app)

GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
GOOGLE_REDIRECT_URI = 'https://127.0.0.1:5000/callback'
GOOGLE_SCOPES = ['https://www.googleapis.com/auth/business.manage',
                 'https://www.googleapis.com/auth/userinfo.profile',
                 'https://www.googleapis.com/auth/userinfo.email']

FACEBOOK_CLIENT_ID = os.environ.get('FACEBOOK_CLIENT_ID', '')
FACEBOOK_CLIENT_SECRET = os.environ.get('FACEBOOK_CLIENT_SECRET', '')
FACEBOOK_REDIRECT_URI = 'https://127.0.0.1:5000/callback'
FACEBOOK_CONFIG_ID = os.environ.get('FACEBOOK_CONFIG_ID', '1541223977452508')

YELP_API_KEY = os.environ.get('YELP_API_KEY', '')

TIER_LIMITS = {
    'Free': 999,
    'Starter': 999,
    'Growth': 999,
    'Pro': 999
}

with app.app_context():
    init_db()
    start_background_worker(app)

@app.before_request
def before_request():
    session.permanent = True

# ==================== HELPERS ====================

def get_current_user():
    """Get current user from session, or None if not logged in / invalid."""
    if 'user_id' not in session:
        return None
    user = User.query.get(session['user_id'])
    if not user:
        session.clear()
        return None
    return user

# ==================== PUBLIC PAGES ====================

@app.route('/')
def home():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('home.html')

@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/features')
def features():
    return render_template('features.html')

@app.route('/pricing')
def pricing():
    return render_template('pricing.html')

@app.route('/blog')
def blog():
    return render_template('blog.html')

@app.route('/help')
def help_center():
    return render_template('help.html')

@app.route('/contact', methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        name = data.get('name', '').strip()
        email = data.get('email', '').strip()
        subject = data.get('subject', '').strip()
        message = data.get('message', '').strip()
        if not name or not email or not message:
            return jsonify({'success': False, 'message': 'All fields are required'}), 400
        from utils.email_service import _send_email
        html = f"""
        <div style="font-family:Arial,sans-serif;max-width:600px;margin:0 auto;background:#f8f9fa;padding:20px;">
            <div style="background:linear-gradient(135deg,#667eea 0%,#764ba2 100%);padding:20px;text-align:center;border-radius:10px 10px 0 0;">
                <h1 style="color:white;margin:0;">New Contact Form Submission</h1>
            </div>
            <div style="background:white;padding:30px;border-radius:0 0 10px 10px;">
                <p><strong>Name:</strong> {name}</p>
                <p><strong>Email:</strong> {email}</p>
                <p><strong>Subject:</strong> {subject or 'No subject'}</p>
                <hr style="border:1px solid #e2e8f0;">
                <p>{message}</p>
            </div>
        </div>
        """
        _send_email('codewithmeonpython@gmail.com', f'Contact: {subject or "No subject"}', html)
        return jsonify({'success': True, 'message': 'Message sent! We will get back to you soon.'})
    return render_template('contact.html')

# ==================== AUTH PAGES ====================

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        captcha_type = data.get('captcha_type', 'math')
        captcha_token = data.get('captcha_token', '')
        captcha_answer = data.get('captcha_answer', '')

        user = User.query.filter_by(email=email).first()
        if not user or not check_password_hash(user.password_hash, password):
            return jsonify({'success': False, 'message': 'Invalid email or password'}), 401

        if not user.is_verified:
            return jsonify({'success': False, 'message': 'Please verify your email first'}), 403

        if captcha_type == 'math':
            if not verify_math_captcha(captcha_token, captcha_answer):
                return jsonify({'success': False, 'message': 'Invalid captcha answer'}), 400
        elif captcha_type == 'slider':
            if not verify_slider_captcha(captcha_token, captcha_answer):
                return jsonify({'success': False, 'message': 'Invalid slider verification'}), 400

        session.permanent = True
        session['user_id'] = user.user_id
        session['email'] = user.email
        session['tier'] = user.subscription_tier
        user.last_login = datetime.utcnow()
        db.session.commit()

        resp = jsonify({'success': True, 'redirect': url_for('dashboard')})
        return resp

    return render_template('login.html', math_captcha=generate_math_captcha())

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        data = request.get_json() if request.is_json else request.form
        email = data.get('email', '').strip().lower()
        password = data.get('password', '')
        captcha_type = data.get('captcha_type', 'math')
        captcha_token = data.get('captcha_token', '')
        captcha_answer = data.get('captcha_answer', '')

        if not email or not password:
            return jsonify({'success': False, 'message': 'Email and password required'}), 400

        if User.query.filter_by(email=email).first():
            return jsonify({'success': False, 'message': 'Email already registered'}), 400

        if captcha_type == 'math':
            if not verify_math_captcha(captcha_token, captcha_answer):
                return jsonify({'success': False, 'message': 'Invalid captcha answer'}), 400
        elif captcha_type == 'slider':
            if not verify_slider_captcha(captcha_token, captcha_answer):
                return jsonify({'success': False, 'message': 'Invalid slider verification'}), 400

        user = User(
            email=email,
            password_hash=generate_password_hash(password),
            subscription_tier='Pro',
            max_connections=TIER_LIMITS['Pro'],
            is_verified=False,
            created_at=datetime.utcnow()
        )
        db.session.add(user)
        db.session.commit()

        token = secrets.token_urlsafe(32)
        verification = VerificationToken(
            user_id=user.user_id,
            token=token,
            expires_at=datetime.utcnow() + timedelta(hours=24)
        )
        db.session.add(verification)
        db.session.commit()

        send_verification_email(email, token)

        return jsonify({'success': True, 'message': 'Account created. Check your email to verify.', 'redirect': url_for('login')})

    return render_template('register.html', math_captcha=generate_math_captcha())

@app.route('/verify-email/<token>')
def verify_email(token):
    verification = VerificationToken.query.filter_by(token=token).first()
    if not verification or verification.expires_at < datetime.utcnow():
        flash('Invalid or expired verification link', 'error')
        return redirect(url_for('login'))

    user = User.query.get(verification.user_id)
    if user:
        user.is_verified = True
        db.session.delete(verification)
        db.session.commit()
        flash('Email verified! You can now log in.', 'success')

    return redirect(url_for('login'))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('home'))

# ==================== GOOGLE AUTH (Login/Register) ====================

@app.route('/auth/google')
def google_auth():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    session['google_auth_flow'] = 'login'
    google_url = initiate_google_auth()
    return redirect(google_url)

# ==================== FACEBOOK AUTH (Login/Register) ====================

@app.route('/auth/facebook')
def facebook_auth():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    session['google_auth_flow'] = 'facebook_login'
    fb_url = initiate_facebook_auth()
    return redirect(fb_url)

# ==================== GOOGLE BUSINESS CONNECTION ====================

@app.route('/connect/google')
def connect_google():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    current_count = ConnectedChannel.query.filter_by(user_id=user.user_id).count()

    if current_count >= user.max_connections:
        flash("Plan limit reached! Upgrade to connect more stores.", "error")
        return redirect(url_for('settings'))

    session['google_auth_flow'] = 'connect'
    google = OAuth2Session(GOOGLE_CLIENT_ID, scope=GOOGLE_SCOPES, redirect_uri=GOOGLE_REDIRECT_URI)
    authorization_url, state = google.authorization_url(
        "https://accounts.google.com/o/oauth2/v2/auth",
        access_type="offline",
        prompt="select_account"
    )

    session['google_oauth_state'] = state
    return redirect(authorization_url)

# ==================== FACEBOOK PAGE CONNECTION ====================

@app.route('/connect/facebook')
def connect_facebook():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    current_count = ConnectedChannel.query.filter_by(user_id=user.user_id).count()

    if current_count >= user.max_connections:
        flash("Plan limit reached! Upgrade to connect more stores.", "error")
        return redirect(url_for('settings'))

    import uuid
    state = str(uuid.uuid4())
    session['oauth_state'] = state
    session['google_auth_flow'] = 'facebook_connect'

    direct_auth_url = (
        f"https://www.facebook.com/v20.0/dialog/oauth"
        f"?client_id={FACEBOOK_CLIENT_ID}"
        f"&redirect_uri={FACEBOOK_REDIRECT_URI}"
        f"&config_id={FACEBOOK_CONFIG_ID}"
        f"&response_type=code"
        f"&state={state}"
    )

    return redirect(direct_auth_url)

# ==================== YELP CONNECTION ====================

@app.route('/connect/yelp', methods=['POST'])
def connect_yelp():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    current_count = ConnectedChannel.query.filter_by(user_id=user.user_id).count()

    if current_count >= user.max_connections:
        flash("Plan limit reached! Upgrade to connect more stores.", "error")
        return redirect(url_for('settings'))

    yelp_url = request.form.get('yelp_url', '').strip()
    if not yelp_url:
        flash("Please enter a Yelp business URL.", "error")
        return redirect(url_for('settings'))

    try:
        if "yelp.com/biz/" in yelp_url:
            business_id = yelp_url.split("yelp.com/biz/")[1].split("?")[0].strip("/")
        else:
            business_id = yelp_url.split("?")[0].strip("/")
    except (IndexError, AttributeError):
        flash("Invalid Yelp URL. Please use a URL like: https://www.yelp.com/biz/your-business-name", "error")
        return redirect(url_for('settings'))

    if not business_id:
        flash("Could not extract business ID from URL.", "error")
        return redirect(url_for('settings'))

    business_name = business_id.replace('-', ' ').title()

    if not YELP_API_KEY or YELP_API_KEY == 'your-yelp-fusion-api-key':
        channel = ConnectedChannel(
            user_id=user.user_id,
            platform_name='Yelp',
            business_name=business_name,
            access_token='',
            platform_account_id=business_id,
            is_active=True
        )
        db.session.add(channel)
        db.session.commit()
        flash(f"Yelp business '{business_name}' connected! Add a Yelp API key in Settings to enable auto-fetch.", "success")
        return redirect(url_for('integrations'))

    headers = {"Authorization": f"Bearer {YELP_API_KEY}", "accept": "application/json"}
    try:
        resp = http_requests.get(f"https://api.yelp.com/v3/businesses/{business_id}", headers=headers, timeout=10)
        if resp.status_code == 200:
            business_name = resp.json().get('name', business_name)
    except Exception:
        pass

    existing = ConnectedChannel.query.filter_by(
        user_id=user.user_id,
        platform_name='Yelp',
        platform_account_id=business_id
    ).first()

    if existing:
        existing.is_active = True
        existing.last_synced = datetime.utcnow()
    else:
        channel = ConnectedChannel(
            user_id=user.user_id,
            platform_name='Yelp',
            business_name=business_name,
            access_token=YELP_API_KEY,
            platform_account_id=business_id,
            is_active=True
        )
        db.session.add(channel)

    db.session.commit()
    flash(f"Successfully connected Yelp business: {business_name}!", "success")
    return redirect(url_for('settings'))

# ==================== UNIFIED OAUTH CALLBACK ====================

@app.route('/callback')
def callback():
    code = request.args.get('code', '')
    state = request.args.get('state', '')
    error = request.args.get('error', '')

    flow = session.pop('google_auth_flow', None)

    if error:
        flash(f'Authentication was cancelled: {error}', 'error')
        if flow == 'login' or flow == 'facebook_login':
            return redirect(url_for('login'))
        return redirect(url_for('settings'))

    if not code:
        flash('Invalid authentication response', 'error')
        return redirect(url_for('login'))

    if flow == 'login':
        result = handle_google_auth_callback(code, state)
        if not result['success']:
            flash(result.get('error', 'Google authentication failed'), 'error')
            return redirect(url_for('login'))

        google_email = result['email']
        user = User.query.filter_by(email=google_email).first()

        if user:
            session.permanent = True
            session['user_id'] = user.user_id
            session['email'] = user.email
            session['tier'] = user.subscription_tier
            user.last_login = datetime.utcnow()
            db.session.commit()
        else:
            user = User(
                email=google_email,
                password_hash=generate_password_hash(secrets.token_urlsafe(16)),
                subscription_tier='Pro',
                max_connections=TIER_LIMITS['Pro'],
                is_verified=True,
                created_at=datetime.utcnow(),
                last_login=datetime.utcnow()
            )
            db.session.add(user)
            db.session.commit()
            session.permanent = True
            session['user_id'] = user.user_id
            session['email'] = user.email
            session['tier'] = 'Pro'

        return redirect(url_for('dashboard'))

    elif flow == 'facebook_login':
        result = handle_facebook_auth_callback(code, state)
        if not result['success']:
            flash(result.get('error', 'Facebook authentication failed'), 'error')
            return redirect(url_for('login'))

        fb_email = result['email']
        if not fb_email:
            flash('Facebook did not return an email. Please grant email permission.', 'error')
            return redirect(url_for('login'))

        user = User.query.filter_by(email=fb_email).first()

        if user:
            session.permanent = True
            session['user_id'] = user.user_id
            session['email'] = user.email
            session['tier'] = user.subscription_tier
            user.last_login = datetime.utcnow()
            db.session.commit()
        else:
            user = User(
                email=fb_email,
                password_hash=generate_password_hash(secrets.token_urlsafe(16)),
                subscription_tier='Pro',
                max_connections=TIER_LIMITS['Pro'],
                is_verified=True,
                created_at=datetime.utcnow(),
                last_login=datetime.utcnow()
            )
            db.session.add(user)
            db.session.commit()
            session.permanent = True
            session['user_id'] = user.user_id
            session['email'] = user.email
            session['tier'] = 'Pro'

        return redirect(url_for('dashboard'))

    elif flow == 'connect':
        if 'user_id' not in session:
            flash('Session expired. Please log in again.', 'error')
            return redirect(url_for('login'))

        google = OAuth2Session(
            GOOGLE_CLIENT_ID,
            state=session.get('google_oauth_state'),
            redirect_uri=GOOGLE_REDIRECT_URI
        )

        try:
            token = google.fetch_token(
                "https://oauth2.googleapis.com/token",
                client_secret=GOOGLE_CLIENT_SECRET,
                authorization_response=request.url
            )
        except Exception as e:
            flash(f"Failed to connect Google account: {str(e)}", "error")
            return redirect(url_for('settings'))

        access_token = token['access_token']

        session['temp_google_token'] = access_token
        session['temp_refresh_token'] = token.get('refresh_token', '')

        discovered_stores = []
        try:
            headers = {'Authorization': f"Bearer {access_token}"}
            account_res = http_requests.get(
                "https://mybusinessaccountmanagement.googleapis.com/v1/accounts",
                headers=headers, timeout=10
            ).json()

            if "accounts" in account_res:
                for acct in account_res["accounts"]:
                    account_name = acct.get("name", "")
                    if account_name:
                        loc_res = http_requests.get(
                            f"https://mybusinessbusinessinformation.googleapis.com/v1/{account_name}/locations?readMask=title,storefrontAddress",
                            headers=headers, timeout=10
                        ).json()
                        for loc in loc_res.get("locations", []):
                            discovered_stores.append({
                                'location_id': loc.get('name', ''),
                                'business_name': loc.get('title', 'Unknown Location'),
                            })
        except Exception:
            pass

        if len(discovered_stores) == 0:
            flash("No Google Business Profile locations found. Make sure you have a Google Business Profile set up.", "error")
            return redirect(url_for('integrations'))

        if len(discovered_stores) == 1:
            store = discovered_stores[0]
            channel = ConnectedChannel(
                user_id=session['user_id'],
                platform_name='Google',
                business_name=store['business_name'],
                access_token=access_token,
                refresh_token=session.get('temp_refresh_token', ''),
                platform_account_id=store['location_id'],
                is_active=True
            )
            db.session.add(channel)
            db.session.commit()
            flash(f"Connected: {store['business_name']}!", "success")
            return redirect(url_for('settings'))

        return render_template('select_business.html', stores=discovered_stores)

    elif flow == 'facebook_connect':
        if 'user_id' not in session:
            flash('Session expired. Please log in again.', 'error')
            return redirect(url_for('login'))

        facebook = OAuth2Session(
            FACEBOOK_CLIENT_ID,
            state=session.pop('oauth_state', None),
            redirect_uri=FACEBOOK_REDIRECT_URI
        )

        try:
            token = facebook.fetch_token(
                "https://graph.facebook.com/v20.0/oauth/access_token",
                client_secret=FACEBOOK_CLIENT_SECRET,
                authorization_response=request.url
            )
        except Exception as e:
            flash(f"Failed to connect Facebook: {str(e)}", "error")
            return redirect(url_for('settings'))

        user_access_token = token.get('access_token')

        try:
            pages_resp = http_requests.get(
                f"https://graph.facebook.com/v20.0/me/accounts?access_token={user_access_token}",
                timeout=10
            ).json()
            pages = pages_resp.get('data', [])
        except Exception:
            pages = []

        if len(pages) == 0:
            flash("No Facebook Pages found for this account.", "error")
            return redirect(url_for('settings'))

        if len(pages) == 1:
            page = pages[0]
            page_token = page.get('access_token', user_access_token)
            ll_user_token = exchange_for_long_lived_token(user_access_token)
            if ll_user_token != user_access_token:
                try:
                    pages_resp2 = http_requests.get(
                        f"https://graph.facebook.com/v20.0/me/accounts?access_token={ll_user_token}",
                        timeout=10
                    ).json()
                    for p2 in pages_resp2.get('data', []):
                        if str(p2.get('id')) == str(page.get('id')):
                            page_token = p2.get('access_token', page_token)
                            break
                except Exception:
                    pass
            channel = ConnectedChannel(
                user_id=session['user_id'],
                platform_name='Facebook',
                business_name=page.get('name', 'Facebook Page'),
                access_token=page_token,
                platform_account_id=page.get('id', ''),
                is_active=True
            )
            db.session.add(channel)
            db.session.commit()
            flash(f"Connected Facebook Page: {page.get('name')}!", "success")
            return redirect(url_for('settings'))

        session['temp_fb_pages'] = pages
        session['temp_fb_short_token'] = user_access_token
        return render_template('select_facebook_page.html', pages=pages)

    else:
        flash('Unknown authentication flow.', 'error')
        return redirect(url_for('login'))

# ==================== STORE/PAGE SELECTION ====================

@app.route('/connect/google/save_store', methods=['POST'])
def save_google_store():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    location_id = request.form.get('location_id', '')
    business_name = request.form.get('business_name', '')
    access_token = session.pop('temp_google_token', '')
    refresh_token = session.pop('temp_refresh_token', '')

    if not location_id:
        flash("No store selected.", "error")
        return redirect(url_for('settings'))

    existing = ConnectedChannel.query.filter_by(
        user_id=session['user_id'],
        platform_name='Google',
        platform_account_id=location_id
    ).first()

    if existing:
        existing.access_token = access_token or existing.access_token
        existing.refresh_token = refresh_token or existing.refresh_token
        existing.is_active = True
        existing.last_synced = datetime.utcnow()
    else:
        channel = ConnectedChannel(
            user_id=session['user_id'],
            platform_name='Google',
            business_name=business_name,
            access_token=access_token,
            refresh_token=refresh_token,
            platform_account_id=location_id,
            is_active=True
        )
        db.session.add(channel)

    db.session.commit()
    flash(f"Connected: {business_name}!", "success")
    return redirect(url_for('settings'))

@app.route('/connect/facebook/save_page', methods=['POST'])
def save_facebook_page():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    page_id = request.form.get('page_id', '')
    page_name = request.form.get('page_name', '')
    pages = session.pop('temp_fb_pages', [])
    short_token = session.pop('temp_fb_short_token', '')

    if not page_id:
        flash("No page selected.", "error")
        return redirect(url_for('settings'))

    page_token = short_token
    for p in pages:
        if str(p.get('id')) == str(page_id):
            page_token = p.get('access_token', short_token)
            break

    ll_user_token = exchange_for_long_lived_token(short_token)
    if ll_user_token != short_token:
        try:
            pages_resp2 = http_requests.get(
                f"https://graph.facebook.com/v20.0/me/accounts?access_token={ll_user_token}",
                timeout=10
            ).json()
            for p2 in pages_resp2.get('data', []):
                if str(p2.get('id')) == str(page_id):
                    page_token = p2.get('access_token', page_token)
                    break
        except Exception:
            pass

    existing = ConnectedChannel.query.filter_by(
        user_id=session['user_id'],
        platform_name='Facebook',
        platform_account_id=page_id
    ).first()

    if existing:
        existing.access_token = page_token
        existing.is_active = True
        existing.last_synced = datetime.utcnow()
    else:
        channel = ConnectedChannel(
            user_id=session['user_id'],
            platform_name='Facebook',
            business_name=page_name,
            access_token=page_token,
            platform_account_id=page_id,
            is_active=True
        )
        db.session.add(channel)

    db.session.commit()
    flash(f"Connected Facebook Page: {page_name}!", "success")
    return redirect(url_for('settings'))

# ==================== DASHBOARD ====================

@app.route('/dashboard')
def dashboard():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    reviews = Review.query.filter_by(user_id=user.user_id).order_by(Review.created_at.desc()).all()
    channels = ConnectedChannel.query.filter_by(user_id=user.user_id).all()
    return render_template('dashboard.html', user=user, reviews=reviews, channels=channels)

@app.route('/settings')
def settings():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    channels = ConnectedChannel.query.filter_by(user_id=user.user_id).all()
    return render_template('settings.html', user=user, channels=channels, tier_limits=TIER_LIMITS)

# ==================== API ROUTES ====================

@app.route('/api/generate-response', methods=['POST'])
def api_generate_response():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    data = request.get_json()
    review_text = data.get('review_text', '')
    review_rating = int(data.get('rating', 5))
    platform = data.get('platform', 'Unknown')
    review_id = data.get('review_id')

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    tone = user.ai_tone if user else 'Professional'
    custom_prompt = user.custom_ai_prompt if user else ''

    business_name = 'Our Business'
    if review_id:
        review = Review.query.get(review_id)
        if review and review.channel_id:
            channel = ConnectedChannel.query.get(review.channel_id)
            if channel:
                business_name = channel.business_name or 'Our Business'

    response_text = generate_ai_response(review_text, review_rating, platform, business_name, tone, custom_prompt)

    if review_id:
        review = Review.query.get(review_id)
        if review:
            review.ai_response = response_text
            review.is_responded = True
            db.session.commit()

    return jsonify({'success': True, 'response': response_text})

@app.route('/api/connect-platform', methods=['POST'])
def api_connect_platform():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    current_count = ConnectedChannel.query.filter_by(user_id=user.user_id).count()

    if current_count >= user.max_connections:
        return jsonify({
            'success': False,
            'message': 'Plan limit reached. Please upgrade to connect more accounts.',
            'limit_reached': True
        }), 403

    data = request.get_json()
    platform = data.get('platform', '')

    if platform == 'Google':
        return jsonify({'success': True, 'redirect': url_for('connect_google')})
    elif platform == 'Facebook':
        return jsonify({'success': True, 'redirect': url_for('connect_facebook')})

    return jsonify({'success': True, 'oauth_url': initiate_oauth(platform, user.user_id)})

@app.route('/api/disconnect/<int:channel_id>', methods=['POST'])
def api_disconnect(channel_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    channel = ConnectedChannel.query.get(channel_id)
    if channel and channel.user_id == session['user_id']:
        db.session.delete(channel)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Channel disconnected'})

    return jsonify({'success': False, 'message': 'Channel not found'}), 404

@app.route('/api/fetch-reviews', methods=['POST'])
def api_fetch_reviews():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    channels = ConnectedChannel.query.filter_by(user_id=session['user_id'], is_active=True).all()
    all_new = []

    for channel in channels:
        from utils.review_monitor import fetch_platform_reviews
        reviews_data = fetch_platform_reviews(channel)
        for rd in reviews_data:
            reviewer = rd.get('reviewer_name', 'Anonymous')
            text = rd.get('review_text', '')
            rating = rd.get('rating', 5)

            existing = Review.query.filter_by(
                user_id=session['user_id'],
                platform_name=channel.platform_name,
                reviewer_name=reviewer,
                review_text=text
            ).first()
            if existing:
                continue

            ai_response = generate_ai_response(
                text, rating, channel.platform_name,
                channel.business_name or 'Your Business'
            )
            sentiment = 'positive' if rating >= 4 else ('negative' if rating <= 2 else 'neutral')
            priority = 90 if rating <= 2 else (50 if rating == 3 else 0)

            new_review = Review(
                user_id=session['user_id'],
                channel_id=channel.channel_id,
                platform_name=channel.platform_name,
                reviewer_name=reviewer,
                review_text=text,
                rating=rating,
                review_date=datetime.utcnow(),
                ai_response=ai_response,
                is_responded=bool(ai_response),
                sentiment=sentiment,
                priority_score=priority,
                created_at=datetime.utcnow()
            )
            db.session.add(new_review)
            all_new.append({'reviewer': reviewer, 'text': text[:100], 'rating': rating})

        channel.last_synced = datetime.utcnow()

    db.session.commit()
    return jsonify({'success': True, 'count': len(all_new), 'reviews': all_new})


@app.route('/api/sync-reviews', methods=['POST'])
def api_sync_reviews():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    results = sync_all_reviews(app)
    channels = ConnectedChannel.query.filter_by(user_id=session['user_id'], is_active=True).all()
    for ch in channels:
        ch.last_synced = datetime.utcnow()
    db.session.commit()

    return jsonify({
        'success': True,
        'synced': results.get('synced', 0),
        'channels_checked': results.get('channels_checked', 0),
        'errors': results.get('errors', [])
    })


@app.route('/api/reviews/add', methods=['POST'])
def api_add_review():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    data = request.get_json()
    reviewer_name = data.get('reviewer_name', 'Anonymous').strip()
    review_text = data.get('review_text', '').strip()
    rating = int(data.get('rating', 5))
    platform = data.get('platform', 'Manual').strip()

    if not review_text:
        return jsonify({'success': False, 'message': 'Review text is required'}), 400

    if rating < 1 or rating > 5:
        rating = 5

    sentiment = 'positive' if rating >= 4 else ('negative' if rating <= 2 else 'neutral')
    priority = 90 if rating <= 2 else (50 if rating == 3 else 0)

    ai_response = generate_ai_response(
        review_text, rating, platform, 'Our Business'
    )

    new_review = Review(
        user_id=session['user_id'],
        channel_id=None,
        platform_name=platform,
        reviewer_name=reviewer_name or 'Anonymous',
        review_text=review_text,
        rating=rating,
        review_date=datetime.utcnow(),
        ai_response=ai_response,
        is_responded=bool(ai_response),
        sentiment=sentiment,
        priority_score=priority,
        created_at=datetime.utcnow()
    )
    db.session.add(new_review)
    db.session.commit()

    return jsonify({
        'success': True,
        'review_id': new_review.review_id,
        'ai_response': ai_response
    })


@app.route('/api/reviews/<int:review_id>/delete', methods=['POST'])
def api_delete_review(review_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    review = Review.query.get(review_id)
    if review and review.user_id == session['user_id']:
        db.session.delete(review)
        db.session.commit()
        return jsonify({'success': True})
    return jsonify({'success': False, 'message': 'Not found'}), 404


@app.route('/api/reviews/<int:review_id>/edit-response', methods=['POST'])
def api_edit_response(review_id):
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    review = Review.query.get(review_id)
    if not review or review.user_id != session['user_id']:
        return jsonify({'success': False, 'message': 'Not found'}), 404

    data = request.get_json()
    new_response = data.get('ai_response', '').strip()
    if not new_response:
        return jsonify({'success': False, 'message': 'Response cannot be empty'}), 400

    review.ai_response = new_response
    review.is_responded = True
    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/captcha/math')
def api_math_captcha():
    return jsonify(generate_math_captcha())

@app.route('/api/captcha/slider')
def api_slider_captcha():
    return jsonify(generate_slider_captcha())

@app.route('/api/debug/facebook/<int:channel_id>')
def api_debug_facebook(channel_id):
    if 'user_id' not in session:
        return jsonify({'error': 'Not authenticated'}), 401

    channel = ConnectedChannel.query.get(channel_id)
    if not channel or channel.user_id != session['user_id']:
        return jsonify({'error': 'Channel not found'}), 404

    page_id = channel.platform_account_id
    token = channel.access_token
    results = {'page_id': page_id, 'token_length': len(token) if token else 0}

    # Check page info
    try:
        r = requests.get(f'https://graph.facebook.com/v20.0/{page_id}', params={
            'access_token': token, 'fields': 'name,id'
        }, timeout=10)
        results['page_info'] = r.json()
    except Exception as e:
        results['page_info_error'] = str(e)

    # Check /ratings
    try:
        r = requests.get(f'https://graph.facebook.com/v20.0/{page_id}/ratings', params={
            'access_token': token,
            'fields': 'review_text,rating,reviewer,created_time',
            'limit': 5
        }, timeout=10)
        results['ratings_status'] = r.status_code
        results['ratings_response'] = r.json()
    except Exception as e:
        results['ratings_error'] = str(e)

    # Check token permissions via debug_token
    try:
        r = requests.get('https://graph.facebook.com/v20.0/debug_token', params={
            'input_token': token,
            'access_token': f'{FACEBOOK_CLIENT_ID}|{FACEBOOK_CLIENT_SECRET}'
        }, timeout=10)
        debug = r.json().get('data', {})
        results['token_scopes'] = debug.get('scopes', [])
        results['token_valid'] = debug.get('is_valid', False)
        results['token_expires'] = debug.get('expires_at', 0)
    except Exception as e:
        results['debug_error'] = str(e)

    return jsonify(results)

@app.route('/api/upgrade-tier', methods=['POST'])
def api_upgrade_tier():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    user.subscription_tier = 'Pro'
    user.max_connections = 999
    db.session.commit()
    session['tier'] = 'Pro'

    return jsonify({'success': True, 'message': 'You are on the Pro plan (free for now!)'})

@app.route('/api/change-password', methods=['POST'])
def api_change_password():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    data = request.get_json()
    current = data.get('current_password', '')
    new_pass = data.get('new_password', '')

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    if not check_password_hash(user.password_hash, current):
        return jsonify({'success': False, 'message': 'Current password incorrect'}), 400

    user.password_hash = generate_password_hash(new_pass)
    db.session.commit()
    return jsonify({'success': True, 'message': 'Password changed successfully'})

@app.route('/api/stats')
def api_stats():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    uid = user.user_id
    channels = ConnectedChannel.query.filter_by(user_id=uid).count()
    total_reviews = Review.query.filter_by(user_id=uid).count()
    responded = Review.query.filter_by(user_id=uid, is_responded=True).count()

    rating_dist = {}
    for i in range(1, 6):
        rating_dist[str(i)] = Review.query.filter_by(user_id=uid, rating=i).count()

    sentiment_dist = {'positive': 0, 'neutral': 0, 'negative': 0}
    for s in ['positive', 'neutral', 'negative']:
        sentiment_dist[s] = Review.query.filter_by(user_id=uid, sentiment=s).count()

    platform_dist = {}
    for r in Review.query.filter_by(user_id=uid).all():
        platform_dist[r.platform_name] = platform_dist.get(r.platform_name, 0) + 1

    return jsonify({
        'success': True,
        'stats': {
            'connected_channels': channels,
            'max_connections': 'Unlimited',
            'total_reviews': total_reviews,
            'responses_generated': responded,
            'response_rate': round(responded / total_reviews * 100, 1) if total_reviews > 0 else 0,
            'tier': user.subscription_tier,
            'rating_distribution': rating_dist,
            'sentiment_distribution': sentiment_dist,
            'platform_distribution': platform_dist
        }
    })

@app.route('/api/settings', methods=['POST'])
def api_update_settings():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    data = request.get_json()
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))

    if 'ai_tone' in data:
        user.ai_tone = data['ai_tone']
    if 'custom_ai_prompt' in data:
        user.custom_ai_prompt = data['custom_ai_prompt']
    if 'email_notifications' in data:
        user.email_notifications = data['email_notifications']

    db.session.commit()
    return jsonify({'success': True, 'message': 'Settings updated!'})

@app.route('/api/reviews/bulk-generate', methods=['POST'])
def api_bulk_generate():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    tone = user.ai_tone or 'Professional'
    custom_prompt = user.custom_ai_prompt or ''

    unanswered = Review.query.filter_by(user_id=user.user_id, is_responded=False).all()
    generated = []

    for review in unanswered:
        channel = ConnectedChannel.query.get(review.channel_id) if review.channel_id else None
        business_name = channel.business_name if channel else 'Our Business'
        response = generate_ai_response(
            review.review_text or '', review.rating or 3,
            review.platform_name, business_name, tone, custom_prompt
        )
        review.ai_response = response
        review.is_responded = True
        generated.append({'review_id': review.review_id, 'response': response})

    db.session.commit()
    return jsonify({'success': True, 'count': len(generated), 'responses': generated})

@app.route('/api/reviews/export')
def api_export_reviews():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    import csv
    import io

    reviews = Review.query.filter_by(user_id=session['user_id']).order_by(Review.created_at.desc()).all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(['ID', 'Platform', 'Reviewer', 'Rating', 'Review', 'Sentiment', 'Tag', 'Priority', 'AI Response', 'Responded', 'Date'])

    for r in reviews:
        writer.writerow([
            r.review_id, r.platform_name, r.reviewer_name, r.rating,
            r.review_text, r.sentiment, r.tag, r.priority_score,
            r.ai_response, 'Yes' if r.is_responded else 'No',
            r.created_at.strftime('%Y-%m-%d %H:%M') if r.created_at else ''
        ])

    from flask import Response
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=reviews_export.csv'}
    )

@app.route('/api/reviews/tag', methods=['POST'])
def api_tag_review():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Not authenticated'}), 401

    data = request.get_json()
    review_id = data.get('review_id')
    tag = data.get('tag', 'General')

    review = Review.query.get(review_id)
    if review and review.user_id == session['user_id']:
        review.tag = tag
        db.session.commit()
        return jsonify({'success': True})

    return jsonify({'success': False, 'message': 'Review not found'}), 404

# ==================== ADDITIONAL PAGES ====================

@app.route('/careers')
def careers():
    return render_template('careers.html')

@app.route('/terms')
def terms():
    return render_template('terms.html')

@app.route('/privacy')
def privacy():
    return render_template('privacy.html')

@app.route('/changelog')
def changelog():
    return render_template('changelog.html')

@app.route('/status')
def status():
    return render_template('status.html')

@app.route('/manage')
def manage():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    channels = ConnectedChannel.query.filter_by(user_id=user.user_id).all()
    return render_template('manage.html', user=user, channels=channels)

@app.route('/integrations')
def integrations():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    channels = ConnectedChannel.query.filter_by(user_id=user.user_id).all()
    return render_template('integrations.html', user=user, channels=channels)

@app.route('/analytics')
def analytics():
    user = get_current_user()
    if not user:
        return redirect(url_for('login'))
    reviews = Review.query.filter_by(user_id=user.user_id).all()
    channels = ConnectedChannel.query.filter_by(user_id=user.user_id).all()
    total = len(reviews)
    avg_rating = round(sum(r.rating for r in reviews) / total, 1) if total else 0
    responded = sum(1 for r in reviews if r.ai_response)
    response_rate = round((responded / total) * 100) if total else 0
    positive = sum(1 for r in reviews if r.sentiment == 'positive')
    neutral = sum(1 for r in reviews if r.sentiment == 'neutral')
    negative = sum(1 for r in reviews if r.sentiment == 'negative')
    google_count = sum(1 for r in reviews if r.platform_name == 'Google')
    facebook_count = sum(1 for r in reviews if r.platform_name == 'Facebook')
    yelp_count = sum(1 for r in reviews if r.platform_name == 'Yelp')
    return render_template('analytics.html', user=user, reviews=reviews, channels=channels,
        total=total, avg_rating=avg_rating, response_rate=response_rate,
        responded=responded, positive=positive, neutral=neutral, negative=negative,
        google_count=google_count, facebook_count=facebook_count, yelp_count=yelp_count)

with app.app_context():
    db.create_all()
    start_background_worker(app)

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000, ssl_context='adhoc')
