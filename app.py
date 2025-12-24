"""
URL Shortener Service with Rate Limiting
"""
from flask import Flask, request, jsonify, redirect
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
import os
import threading
from collections import defaultdict
import time

app = Flask(__name__)

# Configuration
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv(
    'DATABASE_URL', 
    'sqlite:///url_shortener.db'
).replace('postgres://', 'postgresql://')  # Fix for Heroku
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')

db = SQLAlchemy(app)

# Rate Limiter Configuration
RATE_LIMIT_REQUESTS = 5  # 5 requests per minute
RATE_LIMIT_WINDOW = 60   # 60 seconds (1 minute)


class URLMapping(db.Model):
    """Database model for storing URL mappings"""
    __tablename__ = 'url_mappings'
    
    id = db.Column(db.Integer, primary_key=True)
    short_code = db.Column(db.String(10), unique=True, nullable=False, index=True)
    original_url = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def __repr__(self):
        return f'<URLMapping {self.short_code} -> {self.original_url}>'


class RateLimiter:
    """
    Manual Rate Limiter Implementation using Sliding Window Algorithm
    
    Algorithm: Sliding Window Counter
    - Tracks request timestamps for each IP address
    - Maintains a rolling window of requests
    - Thread-safe using locks for concurrent access
    """
    
    def __init__(self, max_requests=5, window_seconds=60):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        # Dictionary to store request timestamps per IP
        # Format: {ip_address: [timestamp1, timestamp2, ...]}
        self.request_history = defaultdict(list)
        # Lock for thread-safe operations
        self.lock = threading.Lock()
    
    def is_allowed(self, ip_address):
        """
        Check if a request from the given IP is allowed.
        Returns (is_allowed, retry_after_seconds)
        """
        current_time = time.time()
        
        with self.lock:
            # Clean old requests outside the window
            window_start = current_time - self.window_seconds
            self.request_history[ip_address] = [
                ts for ts in self.request_history[ip_address]
                if ts > window_start
            ]
            
            # Check if limit exceeded
            if len(self.request_history[ip_address]) >= self.max_requests:
                # Calculate retry after time
                oldest_request = min(self.request_history[ip_address])
                retry_after = int(self.window_seconds - (current_time - oldest_request)) + 1
                return False, retry_after
            
            # Add current request
            self.request_history[ip_address].append(current_time)
            return True, 0
    
    def get_remaining_requests(self, ip_address):
        """Get the number of remaining requests for an IP"""
        current_time = time.time()
        window_start = current_time - self.window_seconds
        
        with self.lock:
            self.request_history[ip_address] = [
                ts for ts in self.request_history[ip_address]
                if ts > window_start
            ]
            return max(0, self.max_requests - len(self.request_history[ip_address]))


# Initialize rate limiter
rate_limiter = RateLimiter(
    max_requests=RATE_LIMIT_REQUESTS,
    window_seconds=RATE_LIMIT_WINDOW
)


def generate_short_code():
    """Generate a unique short code for URL shortening"""
    import random
    import string
    
    # Use alphanumeric characters (excluding similar-looking ones)
    chars = string.ascii_letters + string.digits
    # Remove similar characters: 0, O, I, l
    chars = chars.replace('0', '').replace('O', '').replace('I', '').replace('l', '')
    
    while True:
        # Generate 6-character code
        code = ''.join(random.choices(chars, k=6))
        # Check if code already exists
        if not URLMapping.query.filter_by(short_code=code).first():
            return code


def get_client_ip():
    """Extract client IP address from request"""
    if request.headers.get('X-Forwarded-For'):
        # Handle proxy headers (for deployment)
        return request.headers.get('X-Forwarded-For').split(',')[0].strip()
    return request.remote_addr or '127.0.0.1'


@app.route('/shorten', methods=['POST'])
def shorten_url():
    """
    Shorten URL endpoint with rate limiting
    
    Request body: {"url": "https://example.com"}
    Response: {"short_code": "abc123", "short_url": "http://...", "original_url": "..."}
    """
    # Rate limiting check
    client_ip = get_client_ip()
    is_allowed, retry_after = rate_limiter.is_allowed(client_ip)
    
    if not is_allowed:
        response = jsonify({
            'error': 'Rate limit exceeded',
            'message': f'Too many requests. Please try again after {retry_after} seconds.'
        })
        response.status_code = 429
        response.headers['Retry-After'] = str(retry_after)
        return response
    
    # Validate request
    if not request.is_json:
        return jsonify({'error': 'Content-Type must be application/json'}), 400
    
    data = request.get_json()
    if not data or 'url' not in data:
        return jsonify({'error': 'Missing required field: url'}), 400
    
    original_url = data['url'].strip()
    
    # Validate URL format
    if not original_url:
        return jsonify({'error': 'URL cannot be empty'}), 400
    
    # Basic URL validation
    if not (original_url.startswith('http://') or original_url.startswith('https://')):
        return jsonify({'error': 'URL must start with http:// or https://'}), 400
    
    try:
        # Generate short code
        short_code = generate_short_code()
        
        # Store in database
        url_mapping = URLMapping(
            short_code=short_code,
            original_url=original_url
        )
        db.session.add(url_mapping)
        db.session.commit()
        
        # Build short URL
        base_url = request.host_url.rstrip('/')
        short_url = f"{base_url}/{short_code}"
        
        remaining = rate_limiter.get_remaining_requests(client_ip)
        
        return jsonify({
            'short_code': short_code,
            'short_url': short_url,
            'original_url': original_url,
            'remaining_requests': remaining
        }), 201
    
    except Exception as e:
        db.session.rollback()
        app.logger.error(f"Error shortening URL: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500


@app.route('/<short_code>', methods=['GET'])
def redirect_to_original(short_code):
    """
    Redirect to original URL using short code
    """
    try:
        url_mapping = URLMapping.query.filter_by(short_code=short_code).first()
        
        if not url_mapping:
            return jsonify({'error': 'Short code not found'}), 404
        
        return redirect(url_mapping.original_url, code=302)
    
    except Exception as e:
        app.logger.error(f"Error redirecting: {str(e)}")
        return jsonify({'error': 'Internal server error'}), 500


@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({'status': 'healthy', 'service': 'URL Shortener'}), 200


@app.route('/', methods=['GET'])
def index():
    """API information endpoint"""
    return jsonify({
        'service': 'URL Shortener Service',
        'version': '1.0.0',
        'endpoints': {
            'POST /shorten': 'Shorten a URL (rate limited: 5 requests/minute)',
            'GET /{short_code}': 'Redirect to original URL',
            'GET /health': 'Health check'
        }
    }), 200


@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    return jsonify({'error': 'Internal server error'}), 500


def init_db():
    """Initialize database tables"""
    with app.app_context():
        db.create_all()
        print("Database initialized successfully")

# Initialize database on app startup (works with both direct run and Gunicorn)
# This ensures tables are created when the app starts, even with Gunicorn
_db_initialized = False

def ensure_db_initialized():
    """Ensure database tables are created (only once)"""
    global _db_initialized
    if not _db_initialized:
        with app.app_context():
            db.create_all()
            _db_initialized = True
            print("Database tables initialized")

# Initialize on module load
ensure_db_initialized()

if __name__ == '__main__':
    # Initialize database
    init_db()
    # Run application
    port = int(os.getenv('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=os.getenv('FLASK_ENV') == 'development')

