import os
import threading
import time
import requests
from datetime import datetime, timedelta

_worker_running = False

def start_background_worker(app):
    global _worker_running
    if _worker_running:
        return
    _worker_running = True
    thread = threading.Thread(target=_worker_loop, args=(app,), daemon=True)
    thread.start()
    print("[ReviewMonitor] Background worker started (interval: 5 min)")

def _worker_loop(app):
    while True:
        try:
            with app.app_context():
                _check_for_new_reviews(app)
        except Exception as e:
            print(f"[ReviewMonitor] Background worker error: {e}")
        time.sleep(300)

def sync_all_reviews(app=None):
    """Manual sync — can be called from API endpoint."""
    if app:
        with app.app_context():
            return _check_for_new_reviews(app)
    return {}

def _check_for_new_reviews(app):
    from database import db, ConnectedChannel, Review, User
    from utils.email_service import send_review_notification
    from utils.ai_engine import generate_ai_response

    channels = ConnectedChannel.query.filter_by(is_active=True).all()
    results = {'synced': 0, 'errors': [], 'channels_checked': 0}

    for channel in channels:
        try:
            reviews = fetch_platform_reviews(channel)
            user = User.query.get(channel.user_id)
            new_count = 0

            for review_data in reviews:
                reviewer = review_data.get('reviewer_name', 'Anonymous')
                text = review_data.get('review_text', '')
                rating = review_data.get('rating', 5)

                existing = Review.query.filter_by(
                    user_id=channel.user_id,
                    platform_name=channel.platform_name,
                    reviewer_name=reviewer,
                    review_text=text
                ).first()

                if not existing:
                    ai_response = generate_ai_response(
                        text, rating,
                        channel.platform_name,
                        channel.business_name or 'Your Business'
                    )

                    sentiment = 'neutral'
                    if rating >= 4:
                        sentiment = 'positive'
                    elif rating <= 2:
                        sentiment = 'negative'

                    priority = 0
                    if rating <= 2:
                        priority = 90
                    elif rating == 3:
                        priority = 50

                    new_review = Review(
                        user_id=channel.user_id,
                        channel_id=channel.channel_id,
                        platform_name=channel.platform_name,
                        reviewer_name=reviewer,
                        review_text=text,
                        rating=rating,
                        review_date=datetime.utcnow(),
                        ai_response=ai_response,
                        is_responded=False,
                        sentiment=sentiment,
                        priority_score=priority,
                        created_at=datetime.utcnow()
                    )
                    db.session.add(new_review)
                    new_count += 1

                    if rating <= 3 and user:
                        try:
                            send_review_notification(
                                user.email,
                                channel.business_name or 'Your Business',
                                channel.platform_name,
                                rating
                            )
                        except Exception as e:
                            print(f"[ReviewMonitor] Email notification error: {e}")

            channel.last_synced = datetime.utcnow()
            db.session.commit()
            results['synced'] += new_count
            results['channels_checked'] += 1
            print(f"[ReviewMonitor] Channel {channel.channel_id} ({channel.platform_name}): {new_count} new reviews synced")

        except Exception as e:
            error_msg = f"Channel {channel.channel_id} ({channel.platform_name}): {e}"
            results['errors'].append(error_msg)
            print(f"[ReviewMonitor] Error: {error_msg}")

    return results


def fetch_platform_reviews(channel):
    reviews = []

    if channel.platform_name == 'Google' and channel.access_token:
        location_id = channel.platform_account_id
        if not location_id:
            print("[ReviewMonitor] Google: no location_id stored, skipping")
            return reviews

        token = channel.access_token

        # Refresh token if needed
        if channel.refresh_token:
            try:
                refresh_resp = requests.post('https://oauth2.googleapis.com/token', data={
                    'client_id': os.environ.get('GOOGLE_CLIENT_ID', ''),
                    'client_secret': os.environ.get('GOOGLE_CLIENT_SECRET', ''),
                    'refresh_token': channel.refresh_token,
                    'grant_type': 'refresh_token',
                }, timeout=10)
                if refresh_resp.status_code == 200:
                    new_token = refresh_resp.json().get('access_token', '')
                    if new_token:
                        token = new_token
                        channel.access_token = new_token
                        print("[ReviewMonitor] Google: token refreshed")
            except Exception as e:
                print(f"[ReviewMonitor] Google token refresh error: {e}")

        try:
            # Correct API: requires location_id in path
            url = f'https://mybusinessbusinessinformation.googleapis.com/v1/locations/{location_id}/reviews'
            response = requests.get(
                url,
                headers={'Authorization': f'Bearer {token}'},
                params={'pageSize': 50},
                timeout=15
            )
            print(f"[ReviewMonitor] Google API status: {response.status_code}")
            if response.status_code == 200:
                data = response.json()
                for r in data.get('reviews', []):
                    reviews.append({
                        'reviewer_name': r.get('reviewer', {}).get('displayName', 'Anonymous'),
                        'review_text': r.get('comment', ''),
                        'rating': r.get('starRating', {}).get('stars', 5),
                        'platform': 'Google'
                    })
                print(f"[ReviewMonitor] Google: found {len(reviews)} reviews")
            else:
                print(f"[ReviewMonitor] Google API error: {response.text[:500]}")
        except Exception as e:
            print(f"[ReviewMonitor] Google API exception: {e}")

    elif channel.platform_name == 'Facebook' and channel.access_token:
        page_id = channel.platform_account_id
        token = channel.access_token

        # Facebook only supports /ratings for page reviews
        # Requires pages_read_user_content permission + page access token
        try:
            url = f'https://graph.facebook.com/v20.0/{page_id}/ratings'
            params = {
                'access_token': token,
                'fields': 'review_text,rating,reviewer,created_time,has_rating,has_review',
                'limit': 100
            }
            response = requests.get(url, params=params, timeout=15)
            print(f"[ReviewMonitor] Facebook /ratings status: {response.status_code}")

            if response.status_code == 200:
                data = response.json()
                for r in data.get('data', []):
                    reviewer = r.get('reviewer', {})
                    has_review = r.get('has_review', False)
                    review_text = r.get('review_text', '')
                    rating_val = r.get('rating', 0)

                    # Skip entries that are just ratings without any review text
                    if not review_text and not has_review and rating_val == 0:
                        continue

                    reviews.append({
                        'reviewer_name': reviewer.get('name', 'Anonymous'),
                        'review_text': review_text if review_text else f'Rated {rating_val} stars',
                        'rating': rating_val if rating_val > 0 else 5,
                        'platform': 'Facebook'
                    })

                print(f"[ReviewMonitor] Facebook: found {len(reviews)} reviews via /ratings")
            else:
                err = response.json().get('error', {})
                print(f"[ReviewMonitor] Facebook /ratings error: {err.get('message', response.text[:300])}")
        except Exception as e:
            print(f"[ReviewMonitor] Facebook /ratings exception: {e}")

    elif channel.platform_name == 'Yelp' and channel.platform_account_id:
        from flask import current_app
        yelp_key = current_app.config.get('YELP_API_KEY', '') if current_app else ''
        if not yelp_key:
            import os
            yelp_key = os.environ.get('YELP_API_KEY', '')
        if yelp_key and yelp_key != 'your-yelp-fusion-api-key':
            try:
                response = requests.get(
                    f'https://api.yelp.com/v3/businesses/{channel.platform_account_id}/reviews',
                    headers={'Authorization': f'Bearer {yelp_key}'},
                    timeout=15
                )
                if response.status_code == 200:
                    data = response.json()
                    for r in data.get('reviews', []):
                        reviews.append({
                            'reviewer_name': r.get('user', {}).get('name', 'Anonymous'),
                            'review_text': r.get('text', ''),
                            'rating': r.get('rating', 5),
                            'platform': 'Yelp'
                        })
            except Exception as e:
                print(f"[ReviewMonitor] Yelp API error: {e}")

    return reviews
