# A recipe for building an image: a packaged copy of the app and everything it
# needs to run. Each instruction below becomes a cached "layer".

# Base image: Debian with Python 3.12 preinstalled. "-slim" leaves out build tools
# we do not need, so the image is smaller. Matches the Python version of the venv and CI.
FROM python:3.12-slim

# Do not write .pyc files, and do not buffer output, so logs appear immediately in
# `docker logs`.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# All following commands run from /app inside the image.
WORKDIR /app

# Copy ONLY the dependency list first and install it. Docker caches each layer, and
# this layer only rebuilds when requirements.txt changes. Editing code later reuses
# the cached install, so rebuilds take seconds, not minutes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Now copy the code (.dockerignore keeps .env, .git, .venv and private notes out).
COPY . .

# Do not run as root inside the container: if the app were compromised, the attacker
# would have an unprivileged user, not root.
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

# Documentation only: the app listens on 8000. Publishing the port is done in
# docker-compose.yml.
EXPOSE 8000

# Default command. runserver is for demos; a production image would run gunicorn
# (see README "production improvements").
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
