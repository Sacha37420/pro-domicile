FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
# gunicorn et non runserver (serveur de développement). Réglages et raisons :
# gunicorn.conf.py (fourni par le gabarit).
# Le worker des tâches de fond tourne à côté (DECISIONS.md, D2) ; relancé s'il s'arrête.
CMD ["sh", "-c", "python manage.py migrate --no-input && (while true; do python manage.py worker; sleep 5; done &) && exec gunicorn -c gunicorn.conf.py config.wsgi:application"]
