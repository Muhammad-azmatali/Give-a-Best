import os
import time
import secrets
import requests
from urllib.parse import urlencode

_oauth_states = {}
_google_auth_states = {}
_facebook_auth_states = {}

GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
GOOGLE_REDIRECT_URI = os.environ.get('GOOGLE_REDIRECT_URI', 'https://127.0.0.1:5000/callback')

FACEBOOK_CLIENT_ID = os.environ.get('FACEBOOK_CLIENT_ID', '')
FACEBOOK_CLIENT_SECRET = os.environ.get('FACEBOOK_CLIENT_SECRET', '')
FACEBOOK_REDIRECT_URI = os.environ.get('FACEBOOK_REDIRECT_URI', 'https://127.0.0.1:5000/callback')

# ==================== GOOGLE LOGIN/REGISTER ====================

def initiate_google_auth():
    state = secrets.token_urlsafe(32)
    _google_auth_states[state] = {
        'created_at': time.time()
    }

    params = {
        'client_id': GOOGLE_CLIENT_ID,
        'redirect_uri': GOOGLE_REDIRECT_URI,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'access_type': 'offline',
        'prompt': 'consent'
    }

    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"

def handle_google_auth_callback(code, state):
    state_data = _google_auth_states.get(state)
    if not state_data:
        return {'success': False, 'error': 'Invalid or expired state. Please try again.'}

    del _google_auth_states[state]

    if time.time() - state_data['created_at'] > 300:
        return {'success': False, 'error': 'OAuth session expired. Please try again.'}

    try:
        token_response = requests.post('https://oauth2.googleapis.com/token', data={
            'code': code,
            'client_id': GOOGLE_CLIENT_ID,
            'client_secret': GOOGLE_CLIENT_SECRET,
            'redirect_uri': GOOGLE_REDIRECT_URI,
            'grant_type': 'authorization_code',
        }, timeout=10)

        if token_response.status_code != 200:
            return {'success': False, 'error': 'Failed to authenticate with Google.'}

        token_data = token_response.json()
        access_token = token_data.get('access_token')

        userinfo_response = requests.get(
            'https://www.googleapis.com/oauth2/v2/userinfo',
            headers={'Authorization': f'Bearer {access_token}'},
            timeout=10
        )

        if userinfo_response.status_code != 200:
            return {'success': False, 'error': 'Failed to get user info from Google.'}

        userinfo = userinfo_response.json()

        return {
            'success': True,
            'email': userinfo.get('email', '').lower(),
            'name': userinfo.get('name', ''),
            'google_id': userinfo.get('id', ''),
            'picture': userinfo.get('picture', ''),
        }

    except Exception as e:
        return {'success': False, 'error': f'Google authentication failed: {str(e)}'}

# ==================== FACEBOOK LOGIN/REGISTER ====================

def initiate_facebook_auth():
    state = secrets.token_urlsafe(32)
    _facebook_auth_states[state] = {
        'created_at': time.time(),
        'flow': 'login'
    }

    config_id = os.environ.get('FACEBOOK_CONFIG_ID', '1541223977452508')

    direct_auth_url = (
        f"https://www.facebook.com/v20.0/dialog/oauth"
        f"?client_id={FACEBOOK_CLIENT_ID}"
        f"&redirect_uri={FACEBOOK_REDIRECT_URI}"
        f"&config_id={config_id}"
        f"&response_type=code"
        f"&state={state}"
    )

    return direct_auth_url

def handle_facebook_auth_callback(code, state):
    state_data = _facebook_auth_states.get(state)
    if not state_data:
        return {'success': False, 'error': 'Invalid or expired state. Please try again.'}

    del _facebook_auth_states[state]

    if time.time() - state_data['created_at'] > 300:
        return {'success': False, 'error': 'OAuth session expired. Please try again.'}

    try:
        token_response = requests.get('https://graph.facebook.com/v20.0/oauth/access_token', params={
            'client_id': FACEBOOK_CLIENT_ID,
            'client_secret': FACEBOOK_CLIENT_SECRET,
            'redirect_uri': FACEBOOK_REDIRECT_URI,
            'code': code,
        }, timeout=10)

        if token_response.status_code != 200:
            return {'success': False, 'error': 'Failed to authenticate with Facebook.'}

        token_data = token_response.json()
        access_token = token_data.get('access_token')

        userinfo_response = requests.get(
            'https://graph.facebook.com/v20.0/me',
            params={'fields': 'id,name,email', 'access_token': access_token},
            timeout=10
        )

        if userinfo_response.status_code != 200:
            return {'success': False, 'error': 'Failed to get user info from Facebook.'}

        userinfo = userinfo_response.json()

        return {
            'success': True,
            'email': userinfo.get('email', '').lower(),
            'name': userinfo.get('name', ''),
            'facebook_id': userinfo.get('id', ''),
            'access_token': access_token,
        }

    except Exception as e:
        return {'success': False, 'error': f'Facebook authentication failed: {str(e)}'}

# ==================== FACEBOOK PAGE CONNECT ====================

def initiate_facebook_connect(user_id):
    state = secrets.token_urlsafe(32)
    _facebook_auth_states[state] = {
        'created_at': time.time(),
        'flow': 'connect',
        'user_id': user_id
    }

    params = {
        'client_id': FACEBOOK_CLIENT_ID,
        'redirect_uri': FACEBOOK_REDIRECT_URI,
        'response_type': 'code',
        'scope': 'pages_manage_posts,pages_read_engagement,pages_show_list,pages_read_user_content',
        'state': state,
    }

    return f"https://www.facebook.com/v20.0/dialog/oauth?{urlencode(params)}"

def handle_facebook_connect_callback(code, state):
    state_data = _facebook_auth_states.get(state)
    if not state_data:
        return {'success': False, 'error': 'Invalid or expired state. Please try again.'}

    del _facebook_auth_states[state]

    if time.time() - state_data['created_at'] > 300:
        return {'success': False, 'error': 'OAuth session expired. Please try again.'}

    try:
        token_response = requests.get('https://graph.facebook.com/v20.0/oauth/access_token', params={
            'client_id': FACEBOOK_CLIENT_ID,
            'client_secret': FACEBOOK_CLIENT_SECRET,
            'redirect_uri': FACEBOOK_REDIRECT_URI,
            'code': code,
        }, timeout=10)

        if token_response.status_code != 200:
            return {'success': False, 'error': 'Failed to authenticate with Facebook.'}

        token_data = token_response.json()
        short_token = token_data.get('access_token')

        pages_response = requests.get(
            'https://graph.facebook.com/v20.0/me/accounts',
            params={'fields': 'id,name,access_token', 'access_token': short_token},
            timeout=10
        )

        if pages_response.status_code != 200:
            return {'success': False, 'error': 'Failed to fetch Facebook Pages.'}

        pages = pages_response.json().get('data', [])

        return {
            'success': True,
            'pages': pages,
            'short_token': short_token,
        }

    except Exception as e:
        return {'success': False, 'error': f'Facebook page fetch failed: {str(e)}'}

def exchange_for_long_lived_token(short_token):
    try:
        resp = requests.get('https://graph.facebook.com/v20.0/oauth/access_token', params={
            'grant_type': 'fb_exchange_token',
            'client_id': FACEBOOK_CLIENT_ID,
            'client_secret': FACEBOOK_CLIENT_SECRET,
            'fb_exchange_token': short_token,
        }, timeout=10)
        if resp.status_code == 200:
            return resp.json().get('access_token', short_token)
    except Exception:
        pass
    return short_token

# ==================== GENERIC PLATFORM OAUTH ====================

OAUTH_CONFIGS = {
    'Yelp': {
        'auth_url': 'https://api.yelp.com/oauth2/authorize',
        'token_url': 'https://api.yelp.com/oauth2/token',
        'scope': '',
        'client_id': 'yelp-fake-id',
        'client_secret': 'yelp-fake-secret',
        'redirect_uri': 'https://127.0.0.1:5000/callback',
    }
}

def initiate_oauth(platform, user_id):
    if platform not in OAUTH_CONFIGS:
        return None

    config = OAUTH_CONFIGS[platform]
    state = secrets.token_urlsafe(16)

    _oauth_states[state] = {
        'platform': platform,
        'user_id': user_id,
        'created_at': time.time()
    }

    params = {
        'client_id': config['client_id'],
        'redirect_uri': config['redirect_uri'],
        'state': state,
        'response_type': 'code',
    }
    if config.get('scope'):
        params['scope'] = config['scope']

    return f"{config['auth_url']}?{urlencode(params)}"

def handle_oauth_callback(platform, code, state):
    state_data = _oauth_states.get(state)
    if not state_data:
        return {'success': False, 'error': 'Invalid or expired state parameter'}

    if state_data['platform'] != platform:
        return {'success': False, 'error': 'Platform mismatch'}

    if time.time() - state_data['created_at'] > 600:
        del _oauth_states[state]
        return {'success': False, 'error': 'OAuth session expired'}

    del _oauth_states[state]

    config = OAUTH_CONFIGS.get(platform)
    if not config:
        return {'success': False, 'error': 'Unknown platform'}

    try:
        token_response = requests.post(config['token_url'], data={
            'code': code,
            'client_id': config['client_id'],
            'client_secret': config['client_secret'],
            'redirect_uri': config['redirect_uri'],
            'grant_type': 'authorization_code',
        }, timeout=10)

        if token_response.status_code != 200:
            return {'success': False, 'error': 'Failed to exchange authorization code'}

        token_data = token_response.json()
        access_token = token_data.get('access_token')

        from database import db, ConnectedChannel
        channel = ConnectedChannel(
            user_id=state_data['user_id'],
            platform_name=platform,
            access_token=access_token,
            platform_account_id=token_data.get('user_id', ''),
            is_active=True
        )
        db.session.add(channel)
        db.session.commit()

        return {'success': True, 'channel_id': channel.channel_id}

    except Exception as e:
        return {'success': False, 'error': str(e)}
