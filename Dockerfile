FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends bind9-dnsutils iputils-ping traceroute \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY investigator ./investigator
COPY monitor ./monitor

ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "monitor.main"]
