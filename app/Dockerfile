FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
COPY static ./static
EXPOSE 8080
CMD ["gunicorn", "-b", "127.0.0.1:5000", "-w", "2", "--access-logfile", "-", "app:app"]
