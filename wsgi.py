"""Punto de entrada para servidores WSGI (gunicorn, waitress) y para `flask run`."""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
