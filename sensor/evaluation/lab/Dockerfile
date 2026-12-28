FROM alpine:3.25

RUN apk add --no-cache bind-tools curl dnsmasq nmap openssh python3 tcpdump

# Clave de un solo uso para las sesiones SSH entre contenedores: se crea con la imagen y
# solo da acceso a esta red de laboratorio.
RUN ssh-keygen -A \
    && ssh-keygen -q -t ed25519 -N "" -f /root/.ssh/id_ed25519 \
    && cp /root/.ssh/id_ed25519.pub /root/.ssh/authorized_keys \
    && printf 'StrictHostKeyChecking no\nUserKnownHostsFile /dev/null\nLogLevel ERROR\n' \
       > /root/.ssh/config

COPY traffic.py /traffic.py

ENTRYPOINT ["python3", "-u", "/traffic.py"]
