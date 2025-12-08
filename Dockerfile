# Use Python 3.11 
FROM python:3.11

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first to leverage Docker cache
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy the rest of the application
COPY . .

EXPOSE 9999

# Create directory for logs
RUN mkdir -p logs

# Environment variable for Python to run in unbuffered mode
ENV PYTHONUNBUFFERED=1

# Command to run the bot
CMD ["python", "bot.py"]
