# URL Shortener Service

A minimal but robust Python full-stack application that provides URL shortening functionality with built-in rate limiting to handle high volumes of concurrent requests.

## Features

- **URL Shortening**: Convert long URLs into short, unique codes
- **URL Redirection**: Redirect short codes to original URLs
- **Rate Limiting**: Manual implementation limiting 5 requests per minute per IP address
- **Thread-Safe**: Handles concurrent requests safely
- **Error Handling**: Graceful error handling with appropriate HTTP status codes

## Architecture & Design Choices

### Rate Limiter Implementation

**Algorithm: Sliding Window Counter**

The rate limiter uses a **Sliding Window Counter** algorithm, which provides a good balance between accuracy and performance:

1. **How it works**:
   - Maintains a list of request timestamps for each IP address
   - On each request, removes timestamps older than the time window (60 seconds)
   - Counts remaining timestamps to determine if limit is exceeded
   - If under limit, adds current timestamp and allows request

2. **Why Sliding Window over Fixed Window?**
   - **Fixed Window**: Can allow bursts at window boundaries (e.g., 5 requests at 00:59 and 5 more at 01:00)
   - **Sliding Window**: Provides smoother rate limiting by tracking actual request distribution
   - Better user experience with more predictable rate limiting behavior

3. **Thread Safety**:
   - Uses Python's `threading.Lock()` to ensure atomic operations
   - Prevents race conditions when multiple threads access the same IP's request history
   - Lock is held only during critical sections (checking and updating request history)

4. **Data Structure**:
   - Uses `defaultdict(list)` to store request timestamps per IP
   - In-memory storage for fast access (O(1) lookup, O(n) cleanup where n = requests in window)
   - Automatically cleans old entries on each request to prevent memory leaks

### Concurrency Handling

1. **Thread Safety**:
   - All rate limiter operations are protected by a lock
   - Ensures that checking and updating request counts is atomic
   - Prevents race conditions where two requests from the same IP could both pass the limit check

2. **Database Concurrency**:
   - SQLAlchemy handles database connection pooling
   - Database constraints (unique index on `short_code`) prevent duplicate codes
   - Transaction rollback on errors ensures data consistency

3. **Flask Application Server**:
   - For production, use Gunicorn with multiple workers
   - Each worker has its own rate limiter instance (in-memory)
   - For distributed systems, would need shared storage (Redis)

### Scalability Analysis

**Current Bottleneck: In-Memory Rate Limiter**

If the service needed to handle **10,000 requests per second**, the single biggest bottleneck would be:

1. **In-Memory Rate Limiter Storage**:
   - Current implementation stores rate limit data in memory per process
   - With multiple Gunicorn workers, each has separate rate limit state
   - Cannot share rate limit data across workers/servers
   - Memory usage grows with number of unique IPs

2. **Solution: Distributed Rate Limiter with Redis**:
   - Move rate limiter storage to Redis (in-memory database)
   - All workers/servers share the same Redis instance
   - Use Redis atomic operations (INCR, EXPIRE) for thread-safe counting
   - Redis can handle 100,000+ operations per second
   - Example implementation:
     ```python
     # Pseudo-code for Redis-based rate limiter
     key = f"ratelimit:{ip_address}"
     current = redis.incr(key)
     if current == 1:
         redis.expire(key, 60)  # Set expiration
     if current > 5:
         return False, retry_after
     ```

3. **Additional Scalability Considerations**:
   - **Database**: Use PostgreSQL with connection pooling (PgBouncer)
   - **Caching**: Cache frequently accessed short codes in Redis
   - **Load Balancing**: Use multiple application servers behind a load balancer
   - **CDN**: Serve static assets and redirects through CDN
   - **Database Sharding**: Partition URL mappings by short_code prefix for very large scale

## API Endpoints

### POST /shorten
Shorten a URL.

**Request:**
```json
{
  "url": "https://example.com/very/long/url"
}
```

**Response (201 Created):**
```json
{
  "short_code": "aBc123",
  "short_url": "http://localhost:5000/aBc123",
  "original_url": "https://example.com/very/long/url",
  "remaining_requests": 4
}
```

**Response (429 Too Many Requests):**
```json
{
  "error": "Rate limit exceeded",
  "message": "Too many requests. Please try again after 45 seconds."
}
```
Headers: `Retry-After: 45`

### GET /{short_code}
Redirect to the original URL.

**Response:** 302 Redirect to original URL

**Response (404 Not Found):**
```json
{
  "error": "Short code not found"
}
```

### GET /health
Health check endpoint.

**Response:**
```json
{
  "status": "healthy",
  "service": "URL Shortener"
}
```

### GET /
API information endpoint.

## Local Setup

### Prerequisites
- Python 3.8 or higher
- pip (Python package manager)

### Installation

1. **Clone the repository:**
   ```bash
   git clone <repository-url>
   cd assessment
   ```

2. **Create a virtual environment:**
   ```bash
   python -m venv venv
   
   # On Windows:
   venv\Scripts\activate
   
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Set environment variables (for local development):**
   
   Create a `.env` file in the project root (this file is git-ignored):
   ```
   FLASK_ENV=development
   SECRET_KEY=your-secret-key-here
   DATABASE_URL=sqlite:///url_shortener.db
   PORT=5000
   ```
   
   **Note:** The `.env` file is only for local development. For staging/production environments, use platform-specific environment variable configuration (see Deployment section).

5. **Initialize the database:**
   The database will be automatically created on first run. To manually initialize:
   ```bash
   python -c "from app import app, db; app.app_context().push(); db.create_all()"
   ```

6. **Run the application:**
   ```bash
   python app.py
   ```
   
   Or with Gunicorn (production):
   ```bash
   gunicorn app:app --bind 0.0.0.0:5000 --workers 4
   ```

The application will be available at `http://localhost:5000`

## Testing

### Test URL Shortening
```bash
curl -X POST http://localhost:5000/shorten \
  -H "Content-Type: application/json" \
  -d '{"url": "https://www.example.com"}'
```

### Test Rate Limiting
```bash
# Run this command 6 times quickly to trigger rate limit
for i in {1..6}; do
  curl -X POST http://localhost:5000/shorten \
    -H "Content-Type: application/json" \
    -d '{"url": "https://www.example.com"}'
  echo ""
done
```

### Test Redirect
```bash
# Replace {short_code} with actual code from shorten response
curl -L http://localhost:5000/{short_code}
```

## Deployment

### Deploy to Render

1. **Create a new Web Service** on Render
2. **Connect your Git repository**
3. **Set build command:**
   ```
   pip install -r requirements.txt
   ```
4. **Set start command:**
   ```
   gunicorn app:app --bind 0.0.0.0:$PORT
   ```
5. **Add environment variables:**
   - `DATABASE_URL`: (Auto-provided if using Render PostgreSQL, or use SQLite for free tier)
   - `SECRET_KEY`: Generate a secure random key
   - `FLASK_ENV`: `production`

### Deploy to Heroku

1. **Install Heroku CLI** and login
2. **Create Procfile** (already included):
   ```
   web: gunicorn app:app --bind 0.0.0.0:$PORT
   ```
3. **Deploy:**
   ```bash
   heroku create your-app-name
   git push heroku main
   ```

### Environment Variables Management

**Best Practices:**

1. **Local Development** (`.env` file - NOT committed to git):
   - Create a `.env` file in the project root
   - Used only for local development
   - Automatically loaded by `python-dotenv`

2. **Staging/Production** (Platform environment variables):
   - **DO NOT** use `.env` files in production
   - Configure environment variables through your hosting platform:
     - **Render**: Dashboard → Environment → Add Environment Variable
     - **Heroku**: `heroku config:set KEY=value` or Dashboard → Settings → Config Vars
   - This is more secure and follows the [12-Factor App](https://12factor.net/config) methodology

3. **Template** (`.env.example` - committed to git):
   - Shows required environment variables without sensitive values
   - Helps other developers know what to configure

**Required Environment Variables:**

- `DATABASE_URL`: Database connection string
  - Local: `sqlite:///url_shortener.db`
  - Production: PostgreSQL connection string (auto-provided by Render/Heroku)
- `SECRET_KEY`: Secure random key for Flask sessions (generate with: `python -c "import secrets; print(secrets.token_hex(32))"`)
- `PORT`: Port number (usually auto-set by hosting platform)
- `FLASK_ENV`: `development` (local) or `production` (staging/production)

## Project Structure

```
assessment/
├── app.py                 # Main application file
├── requirements.txt       # Python dependencies
├── README.md             # This file
├── Procfile              # Heroku deployment config
├── runtime.txt           # Python version specification
└── .env                  # Environment variables (not in git)
```

## Error Handling

The application handles various error scenarios:

- **400 Bad Request**: Invalid or missing URL in request
- **404 Not Found**: Short code doesn't exist
- **429 Too Many Requests**: Rate limit exceeded (with Retry-After header)
- **500 Internal Server Error**: Database or server errors

## Code Quality

- Follows PEP 8 Python style guidelines
- Clear separation of concerns (models, rate limiter, routes)
- Meaningful variable and function names
- Comprehensive error handling
- Thread-safe rate limiting implementation
- Database transaction management

## License

This project is created for technical assessment purposes.

