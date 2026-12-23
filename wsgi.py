"""For production servers: gunicorn wsgi:app"""
from pathfinder import create_app

app = create_app()
