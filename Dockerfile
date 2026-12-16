# Εικόνα για Hugging Face Spaces (Docker SDK). Τοπικά:
#   docker build -t pvdrops .
#   docker run -p 7860:7860 pvdrops        → http://localhost:7860
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Το Hugging Face τρέχει το container ως χρήστη με uid 1000.
RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY --chown=user . .
# Φάκελοι όπου γράφει η εφαρμογή (βάση SQLite, δορυφορικές εικόνες).
RUN mkdir -p data cache && chown -R user:user /home/user/app

USER user
EXPOSE 7860
CMD ["python", "run.py", "--host", "0.0.0.0", "--port", "7860"]
