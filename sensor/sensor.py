from scapy.all import sniff
from features import FlowAggregator
from model import score_vector


def on_window_update(src_ip, vector):
    result = score_vector (vector)
    label = "ANOMALÍA" if result ["prediction"] == -1 else "normal"
    print(f"[{src_ip}] {label} score={result ['score']:.4f} {vector}") 



aggregator = FlowAggregator(on_window_update)


def handle_packet(packet):
    aggregator.handle_packet(packet)


if __name__ == "__main__":
    print("Sensor escuchando...")
    aggregator.start()
    sniff(iface="br-vlancorp", prn=handle_packet, store=False)
