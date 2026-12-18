FROM python:3.12-slim

WORKDIR /app

# Copy and install dependencies directly into the container
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy your application code (make sure your local venv is in .dockerignore!)
COPY . .

CMD ["python", "app.py"]
