"""
Simple test script for URL Shortener API
Run this after starting the server to verify functionality
"""
import requests
import time
import json

BASE_URL = "http://localhost:5000"


def test_health_check():
    """Test health check endpoint"""
    print("Testing health check...")
    response = requests.get(f"{BASE_URL}/health")
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}\n")


def test_shorten_url():
    """Test URL shortening"""
    print("Testing URL shortening...")
    data = {"url": "https://www.example.com/very/long/url/path"}
    response = requests.post(f"{BASE_URL}/shorten", json=data)
    print(f"Status: {response.status_code}")
    print(f"Response: {json.dumps(response.json(), indent=2)}\n")
    return response.json().get("short_code")


def test_redirect(short_code):
    """Test URL redirection"""
    print(f"Testing redirect for code: {short_code}")
    response = requests.get(f"{BASE_URL}/{short_code}", allow_redirects=False)
    print(f"Status: {response.status_code}")
    print(f"Location: {response.headers.get('Location')}\n")


def test_rate_limiting():
    """Test rate limiting (5 requests per minute)"""
    print("Testing rate limiting...")
    print("Making 6 requests quickly (should allow 5, reject 6th)...\n")
    
    for i in range(6):
        data = {"url": f"https://www.example.com/test{i}"}
        response = requests.post(f"{BASE_URL}/shorten", json=data)
        
        if response.status_code == 429:
            print(f"Request {i+1}: RATE LIMITED ✅")
            print(f"  Status: {response.status_code}")
            print(f"  Retry-After: {response.headers.get('Retry-After')} seconds")
            print(f"  Response: {response.json()}\n")
        elif response.status_code == 201:
            remaining = response.json().get("remaining_requests", "N/A")
            print(f"Request {i+1}: ALLOWED (Remaining: {remaining})")
        else:
            print(f"Request {i+1}: ERROR - {response.status_code}")
        time.sleep(0.1)  # Small delay between requests


def test_invalid_url():
    """Test invalid URL handling"""
    print("Testing invalid URL...")
    data = {"url": "not-a-valid-url"}
    response = requests.post(f"{BASE_URL}/shorten", json=data)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}\n")


def test_missing_url():
    """Test missing URL field"""
    print("Testing missing URL field...")
    data = {}
    response = requests.post(f"{BASE_URL}/shorten", json=data)
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}\n")


def test_not_found():
    """Test non-existent short code"""
    print("Testing non-existent short code...")
    response = requests.get(f"{BASE_URL}/nonexistent")
    print(f"Status: {response.status_code}")
    print(f"Response: {response.json()}\n")


if __name__ == "__main__":
    print("=" * 50)
    print("URL Shortener API Test Suite")
    print("=" * 50)
    print()
    
    try:
        # Test 1: Health check
        test_health_check()
        
        # Test 2: Shorten URL
        short_code = test_shorten_url()
        
        # Test 3: Redirect
        if short_code:
            test_redirect(short_code)
        
        # Test 4: Invalid URL
        test_invalid_url()
        
        # Test 5: Missing URL
        test_missing_url()
        
        # Test 6: Not found
        test_not_found()
        
        # Test 7: Rate limiting
        test_rate_limiting()
        
        print("=" * 50)
        print("All tests completed!")
        print("=" * 50)
        
    except requests.exceptions.ConnectionError:
        print("ERROR: Could not connect to server.")
        print("Make sure the server is running on http://localhost:5000")
    except Exception as e:
        print(f"ERROR: {str(e)}")

