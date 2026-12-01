import json
import random
import string
import paho.mqtt.client as mqtt
from app.core.config import settings
from app.services.telemetry_cache import cache
from app.services.db_service import db_service

class MqttIngestionService:
    def __init__(self):
        self.broker = settings.MQTT_BROKER
        self.port = settings.MQTT_PORT
        self.topic = settings.MQTT_TOPIC
        self.topics = list(dict.fromkeys([*settings.MQTT_TOPICS, settings.MQTT_TOPIC]))
        rand_id = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
        self.client_id = f"lokmangal_backend_{rand_id}"
        self.client = None
        self.is_connected = False

    def on_connect(self, client, userdata, flags, rc, properties=None):
        print(f"[MQTT SERVICE] Connected to {self.broker}:{self.port} with code {rc}")
        self.is_connected = True
        for t in self.topics:
            client.subscribe(t, qos=0)
            print(f"[MQTT SERVICE] Subscribed to live stream: '{t}'")

    def on_disconnect(self, client, userdata, flags, rc, properties=None):
        print(f"[MQTT SERVICE WARNING] Disconnected from broker (rc: {rc}). Auto-reconnecting...")
        self.is_connected = False

    def on_message(self, client, userdata, msg):
        try:
            payload_str = msg.payload.decode("utf-8", errors="replace")
            data = json.loads(payload_str)
            if isinstance(data, dict) and "d" in data:
                cache.update_from_topic_payload(msg.topic, data)
                db_service.enqueue_packet(msg.topic, data)
            else:
                cache.update_from_payload(data)
        except Exception as e:
            print(f"[MQTT ERROR] Failed to parse telemetry payload on '{msg.topic}': {e}")

    def start(self):
        if self.client and self.is_connected:
            print("[MQTT SERVICE] Already connected. Skipping redundant start.")
            return

        try:
            self.client = mqtt.Client(
                mqtt.CallbackAPIVersion.VERSION2, 
                client_id=self.client_id, 
                clean_session=True
            )
        except Exception:
            self.client = mqtt.Client(client_id=self.client_id, clean_session=True)

        self.client.on_connect = self.on_connect
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message

        print(f"[MQTT SERVICE] Non-blocking connect to {self.broker}:{self.port} as '{self.client_id}'...")
        try:
            self.client.connect_async(self.broker, self.port, 60)
            self.client.loop_start()
        except Exception as e:
            print(f"[MQTT CONNECTION ERROR] {e}")

    def stop(self):
        if self.client:
            print("[MQTT SERVICE] Stopping MQTT client loop...")
            self.client.loop_stop()
            self.client.disconnect()

mqtt_service = MqttIngestionService()
