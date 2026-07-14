import random
import string
import time
import hashlib
import json

_math_challenges = {}
_slider_challenges = {}

def generate_math_captcha():
    operations = [
        ('+', lambda a, b: a + b),
        ('-', lambda a, b: a - b),
        ('*', lambda a, b: a * b),
    ]

    op_symbol, op_func = random.choice(operations)

    if op_symbol == '*':
        a = random.randint(1, 12)
        b = random.randint(1, 12)
    elif op_symbol == '-':
        a = random.randint(5, 20)
        b = random.randint(1, a)
    else:
        a = random.randint(1, 20)
        b = random.randint(1, 20)

    answer = op_func(a, b)
    token = secrets_token()

    _math_challenges[token] = {
        'answer': answer,
        'created_at': time.time(),
        'expires': 120
    }

    _cleanup_old_challenges(_math_challenges)

    return {
        'token': token,
        'question': f"What is {a} {op_symbol} {b}?",
        'type': 'math'
    }

def verify_math_captcha(token, answer):
    challenge = _math_challenges.get(token)
    if not challenge:
        return False

    if time.time() - challenge['created_at'] > challenge['expires']:
        del _math_challenges[token]
        return False

    try:
        user_answer = int(str(answer).strip())
        result = user_answer == challenge['answer']
    except (ValueError, TypeError):
        result = False

    del _math_challenges[token]
    return result

def generate_slider_captcha():
    target = random.randint(30, 90)
    token = secrets_token()

    _slider_challenges[token] = {
        'target': target,
        'created_at': time.time(),
        'expires': 60
    }

    _cleanup_old_challenges(_slider_challenges)

    return {
        'token': token,
        'target': target,
        'width': 100,
        'tolerance': 3,
        'type': 'slider'
    }

def verify_slider_captcha(token, position):
    challenge = _slider_challenges.get(token)
    if not challenge:
        return False

    if time.time() - challenge['created_at'] > challenge['expires']:
        del _slider_challenges[token]
        return False

    try:
        user_pos = float(position)
        target = challenge['target']
        tolerance = 3
        result = abs(user_pos - target) <= tolerance
    except (ValueError, TypeError):
        result = False

    del _slider_challenges[token]
    return result

def secrets_token():
    return hashlib.sha256(f"{time.time()}{random.random()}".encode()).hexdigest()[:32]

def _cleanup_old_challenges(store):
    now = time.time()
    expired = [k for k, v in store.items() if now - v['created_at'] > v['expires']]
    for k in expired:
        del store[k]
