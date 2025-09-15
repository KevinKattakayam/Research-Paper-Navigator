FROM python:3.9-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && \
    apt-get install -y build-essential tesseract-ocr wget && \
    apt-get clean

# Set environment variable to avoid Python buffering issues
ENV PYTHONUNBUFFERED=1

# Copy all code and requirements
COPY . .

# Install Python packages
RUN pip install --upgrade pip
RUN pip install --no-cache-dir -r requirements.txt

# Download spaCy language model
RUN python -m spacy download en_core_web_sm

# Download all relevant NLTK models and tokenizers
RUN python -c "import nltk; \
    nltk.download('punkt'); \
    nltk.download('stopwords'); \
    nltk.download('wordnet'); \
    nltk.download('omw-1.4'); \
    nltk.download('averaged_perceptron_tagger');"

# Set NLTK_DATA env so NLTK always finds resources
ENV NLTK_DATA=/usr/local/nltk_data

EXPOSE 8501

CMD ["streamlit", "run", "app.py", "--server.port=8501", "--server.address=0.0.0.0"]
