# One image for every machine in the lab. start.sh gives each one its role.
FROM ubuntu:24.04

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bind9-dnsutils dnsmasq-base iproute2 iptables iputils-ping procps \
        python3 python3-pip traceroute \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --break-system-packages -r requirements.txt "anthropic>=1,<2"

COPY lab/start.sh /start.sh
COPY investigator ./investigator
COPY monitor ./monitor
COPY lab/devices.yml .

ENV PYTHONUNBUFFERED=1
CMD ["sh", "/start.sh"]
