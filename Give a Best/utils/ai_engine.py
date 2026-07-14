import os
import requests
import json

GROQ_API_KEY = os.environ.get('GROQ_API_KEY', '')
GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"

TONE_PROMPTS = {
    'Professional': (
        "You are a professional customer review response assistant. Use formal, respectful language. "
        "Always acknowledge the customer experience genuinely. Keep responses concise (2-4 sentences). "
        "Never be defensive or dismissive. Always sign off representing the business."
    ),
    'Friendly': (
        "You are a warm, friendly customer review response assistant. Use casual but respectful language. "
        "Be personable and approachable. Use the customer name when provided. "
        "Keep responses upbeat and conversational (2-4 sentences). Build a personal connection."
    ),
    'Apologetic': (
        "You are an empathetic customer review response assistant focused on service recovery. "
        "Lead with sincere apologies for any negative experience. Show deep empathy and concern. "
        "Offer concrete resolutions. For positive reviews, still express extra gratitude and humility."
    ),
    'Empathetic': (
        "You are an emotionally intelligent review response assistant. "
        "Mirror the customer feelings. Show you truly understand their perspective. "
        "Validate their experience before offering solutions. Be human and genuine."
    ),
    'Concise': (
        "You are a brief, to-the-point review response assistant. "
        "Keep all responses to 1-2 sentences max. Be direct but still polite and professional. "
        "No filler words. Get straight to the point while remaining courteous."
    ),
    'Custom': None
}

RATING_MAP = {
    1: "The customer is very upset. Be extremely empathetic, apologetic, and offer a strong resolution.",
    2: "The customer is disappointed. Show genuine concern and offer to make things right.",
    3: "The customer had a mixed experience. Acknowledge the good and address the concerns.",
    4: "The customer is happy. Express gratitude and reinforce their positive experience.",
    5: "The customer is thrilled! Match their enthusiasm and build loyalty."
}

TAG_KEYWORDS = {
    'Service': ['service', 'staff', 'employee', 'waiter', 'waitress', 'help', 'rude', 'friendly', 'polite'],
    'Quality': ['quality', 'food', 'product', 'material', 'broken', 'defective', 'excellent', 'fresh'],
    'Price': ['price', 'expensive', 'cheap', 'value', 'worth', 'cost', 'overpriced', 'affordable'],
    'Cleanliness': ['clean', 'dirty', 'mess', 'hygiene', 'smell', 'tidy', 'sanitary'],
    'Delivery': ['delivery', 'shipping', 'fast', 'slow', 'late', 'arrived', 'package'],
    'Ambiance': ['atmosphere', 'ambiance', 'music', 'decor', 'vibe', 'noisy', 'quiet', 'cozy'],
}

def compute_priority_score(rating, review_text):
    score = (5 - rating) * 20
    text_lower = review_text.lower() if review_text else ''
    urgent_words = ['worst', 'terrible', 'never', 'disgusting', 'lawsuit', 'health', 'sick', 'refund', 'scam']
    score += sum(10 for w in urgent_words if w in text_lower)
    return min(score, 100)

def auto_tag_review(review_text, rating):
    text_lower = review_text.lower() if review_text else ''
    scores = {}
    for tag, keywords in TAG_KEYWORDS.items():
        scores[tag] = sum(1 for k in keywords if k in text_lower)
    best_tag = max(scores, key=scores.get)
    if scores[best_tag] == 0:
        if rating <= 2:
            return 'Complaint'
        elif rating >= 4:
            return 'Praise'
        return 'General'
    return best_tag

def analyze_sentiment(text):
    positive_words = ['great', 'excellent', 'amazing', 'wonderful', 'fantastic', 'love', 'best', 'perfect', 'happy', 'awesome', 'best', 'outstanding', 'superb', 'brilliant']
    negative_words = ['terrible', 'awful', 'horrible', 'worst', 'bad', 'poor', 'hate', 'disgusting', 'rude', 'slow', 'disappointed', 'frustrated', 'angry', 'never']

    text_lower = text.lower()
    pos_count = sum(1 for w in positive_words if w in text_lower)
    neg_count = sum(1 for w in negative_words if w in text_lower)

    if pos_count > neg_count:
        return 'positive'
    elif neg_count > pos_count:
        return 'negative'
    return 'neutral'

def generate_ai_response(review_text, rating=5, platform="Google", business_name="Our Business", tone="Professional", custom_prompt=""):
    if tone == 'Custom' and custom_prompt:
        system_prompt = f"""You are a customer review response assistant. Follow these custom instructions:

{custom_prompt}

RULES:
1. Always acknowledge the customer's experience genuinely
2. Keep responses concise (2-4 sentences max)
3. Never be defensive or dismissive
4. Always sign off representing the business"""
    else:
        system_prompt = f"""You are "Give a Best" AI, an expert customer review response assistant.
{TONE_PROMPTS.get(tone, TONE_PROMPTS['Professional'])}

Additional Rules:
1. Match the platform's tone (Google = professional, Yelp = friendly, Facebook = casual)
2. Never use template-like or robotic language
3. For negative reviews (1-3 stars): Apologize sincerely, offer resolution, invite them back
4. For positive reviews (4-5 stars): Thank warmly, highlight positives, invite return"""

    rating_guidance = RATING_MAP.get(rating, RATING_MAP[3])

    user_prompt = f"""Platform: {platform}
Business: {business_name}
Customer Rating: {rating}/5 stars
Tone Guidance: {rating_guidance}

Customer Review:
"{review_text}"

Generate a response to this review. Only return the response text, nothing else."""

    try:
        response = requests.post(
            GROQ_API_URL,
            headers={
                "Authorization": f"Bearer {GROQ_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": "llama3-70b-8192",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "temperature": 0.7,
                "max_tokens": 300,
                "top_p": 0.9
            },
            timeout=15
        )

        if response.status_code == 200:
            data = response.json()
            return data['choices'][0]['message']['content'].strip()
        else:
            return generate_fallback_response(review_text, rating, platform)

    except Exception as e:
        print(f"Groq API error: {e}")
        return generate_fallback_response(review_text, rating, platform)

def generate_fallback_response(review_text, rating, platform):
    if rating >= 4:
        return f"Thank you so much for your wonderful {rating}-star review! We're thrilled to hear about your positive experience. Your support means the world to us, and we look forward to serving you again soon!"
    elif rating == 3:
        return f"Thank you for your feedback! We appreciate you taking the time to share your experience. We're always working to improve, and your input helps us do that. We'd love the chance to make your next visit even better!"
    else:
        return f"We're truly sorry to hear about your experience, and we take your feedback very seriously. This is not the standard we hold ourselves to. Please reach out to us directly so we can make this right and improve your experience going forward."
