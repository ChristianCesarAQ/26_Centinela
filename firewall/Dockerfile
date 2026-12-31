FROM alpine:3.25

RUN apk add --no-cache nftables python3

COPY firewall.py /

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1

CMD ["python3", "/firewall.py"]
