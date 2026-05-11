FROM python:3.12-slim

WORKDIR /app

RUN apt-get update --fix-missing || true && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN git init && git config user.email "docker@example.com" && git config user.name "Docker" && echo "db.sqlite3\n__pycache__\n*.pyc\n*.pyo" > .gitignore && git add . && git commit -m "Initial commit"

RUN python manage.py migrate && git add -A && git commit -m "Add database and cache files" --allow-empty

EXPOSE 8000

CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]