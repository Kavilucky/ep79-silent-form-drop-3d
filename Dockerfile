FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
WORKDIR /app
RUN pip install --no-cache-dir playwright==1.58.0 "psycopg[binary]>=3.2,<4"
COPY core.py db.py site.py monitor.py /app/
ENV PYTHONUNBUFFERED=1
CMD ["python","monitor.py"]
