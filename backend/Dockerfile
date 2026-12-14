FROM python:3.12-slim

# Logs appear at once, and Python writes no .pyc files into the container.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

WORKDIR /srv/backend

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY portfolio_ai ./portfolio_ai

# The application needs no system access, so it does not run as root.
RUN useradd --system --no-create-home app
USER app

EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
