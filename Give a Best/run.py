#!/usr/bin/env python3
"""Give a Best - Launch Script"""
import os
import sys

def check_python():
    if sys.version_info < (3, 8):
        print("Python 3.8+ required")
        sys.exit(1)

def install_deps():
    print("Installing dependencies...")
    os.system("pip install -r requirements.txt")

def setup_env():
    os.environ.setdefault('SMTP_EMAIL', 'your-email@gmail.com')
    os.environ.setdefault('SMTP_PASSWORD', 'yjskflkm tjirnjyb')
    os.environ.setdefault('APP_URL', 'http://localhost:5000')

def main():
    check_python()
    install_deps()
    setup_env()

    print("\n" + "="*50)
    print("  Give a Best - AI Review Management")
    print("  Starting server on http://localhost:5000")
    print("="*50 + "\n")

    from app import app
    app.run(debug=True, host='0.0.0.0', port=5000)

if __name__ == '__main__':
    main()
