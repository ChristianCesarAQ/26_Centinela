FROM kalilinux/kali-rolling

# El paquete marca nmap con NET_ADMIN, y el kernel impide ejecutarlo en un contenedor que no
# tenga ese permiso. Como root no necesita la marca.
RUN apt-get update && apt-get install -y --no-install-recommends iproute2 libcap2-bin nmap \
    && setcap -r /usr/lib/nmap/nmap \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /scripts
COPY scripts/ .
RUN chmod +x *.sh

CMD ["sleep", "infinity"]
