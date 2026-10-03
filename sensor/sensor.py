from scapy.all import sniff
from features import FlowAggregator


def on_window_closed(src_ip, vector):
    print(f"[{src_ip}] {vector}")


aggregator = FlowAggregator(on_window_closed)


def handle_packet(packet):
    aggregator.handle_packet(packet)


if __name__ == "__main__":
    print("Sensor escuchando...")
    aggregator.start()
    sniff(iface="br-vlancorp", prn=handle_packet, store=False)
