#!/bin/sh
# Sets up one lab machine. Restarting a container runs this again,
# which puts the machine back into its healthy state.
set -e

case "$ROLE" in
  probe)    # the investigator works from here
    ip route add 10.10.2.0/24 via 10.10.1.2
    ip route add 10.10.3.0/24 via 10.10.1.2
    ip route replace default via 10.10.9.1  # the real internet
    # Ask the lab's DNS server about .lab names, and Docker about all others.
    # So Telegram and the AI mode still work while the lab's DNS is broken.
    dnsmasq --no-resolv --no-hosts --cache-size=0 --listen-address=127.0.0.1 \
      --bind-interfaces --server=/lab/10.10.1.53 --server=127.0.0.11
    echo "nameserver 127.0.0.1" > /etc/resolv.conf
    ;;
  dns)      # answers "where is shop.lab?"
    echo "10.10.3.80 shop.lab" > /etc/lab-hosts
    # --local: this server alone decides which .lab names exist
    dnsmasq --no-resolv --no-hosts --addn-hosts=/etc/lab-hosts --local=/lab/
    ;;
  router1)  # office <-> core
    ip route del default
    ip route add 10.10.3.0/24 via 10.10.2.3
    ;;
  router2)  # core <-> servers
    ip route del default
    ip route add 10.10.1.0/24 via 10.10.2.2
    ;;
  web)      # the service that users need
    ip route add 10.10.1.0/24 via 10.10.3.2
    ip route add 10.10.2.0/24 via 10.10.3.2
    mkdir -p /srv/www
    echo "Lab shop is open" > /srv/www/index.html
    python3 -m http.server 80 --directory /srv/www &
    ;;
esac

# A machine remembers its neighbours for up to 45 seconds, so an unplugged one is
# noticed late. A real alert comes a minute after the fault, when that has passed.
# The lab investigates at once, so here the memory is a few seconds long.
for link in /sys/class/net/eth*; do
  ip ntable change name arp_cache dev "$(basename "$link")" base_reachable 3000 delay_probe 1000
done

exec sleep infinity
