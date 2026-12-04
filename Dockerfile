FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Firefox, as in Kailua: Playwright's ARM64 Chromium crashes on the Pi's
# Debian Trixie, and install-deps fails there, so the libraries are listed.
RUN python3 -m playwright install firefox
RUN apt-get update && apt-get install -y --no-install-recommends \
    libxcb-shm0 \
    libx11-xcb1 \
    libx11-6 \
    libxcb1 \
    libxext6 \
    libxrandr2 \
    libxcomposite1 \
    libxcursor1 \
    libxdamage1 \
    libxfixes3 \
    libxi6 \
    libgtk-3-0 \
    libpangocairo-1.0-0 \
    libpango-1.0-0 \
    libatk1.0-0 \
    libcairo-gobject2 \
    libcairo2 \
    libgdk-pixbuf-xlib-2.0-0 \
    libglib2.0-0 \
    libxrender1 \
    libasound2 \
    libfreetype6 \
    libfontconfig1 \
    libdbus-1-3 \
    fonts-dejavu-core \
    libnss3 \
    libnspr4 \
    libatk-bridge2.0-0 \
    libatspi2.0-0 \
    libcups2 \
    libdrm2 \
    libxkbcommon0 \
    libgbm1 \
    && rm -rf /var/lib/apt/lists/*

COPY . .

# Last, so a new commit rebuilds only this layer. The pipeline passes the
# commit and /health reports it, which is how a deploy is told from a build.
ARG GIT_SHA=unknown
ENV GIT_SHA=$GIT_SHA
ENV FLASK_APP=run.py
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

EXPOSE 7004

# A publish loads the whole guide, media hashes included, before it answers:
# on the Pi that can outlast gunicorn's default 30 seconds for a large guide.
CMD ["gunicorn", "--bind", "0.0.0.0:7004", "--workers", "2", "--timeout", "120", "run:app"]
