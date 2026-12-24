# Paho MQTT 2.x Guide for Python IoT Applications

## 1. Creating a Client (paho-mqtt 2.x)

In `paho-mqtt >= 2.0`, always pass `CallbackAPIVersion.VERSION2` to avoid deprecation errors:

```python
import ssl
import paho.mqtt.client as mqtt

client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="group03-smart-agriculture",
    protocol=mqtt.MQTTv311,
)

# Enable TLS for port 8883 (e.g., mqtt.digi2t.uz:8883, anonymous auth)
client.tls_set(cert_reqs=ssl.CERT_REQUIRED, tls_version=ssl.PROTOCOL_TLS_CLIENT)
```

If credentials are configured via environment variables (never hardcoded):

```python
if username:
    client.username_pw_set(username, password)
```

## 2. Callback Signatures (VERSION2)

```python
def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0 or not reason_code.is_failure:
        client.subscribe(topic_prefix, qos=0)
    else:
        # record connection_refused state
        pass

def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    # Mark status as 'reconnecting' if disconnect was unexpected
    pass

def on_message(client, userdata, message):
    # message.topic (str), message.payload (bytes)
    # Never allow exceptions to escape on_message!
    pass
```

## 3. Non-Blocking Connection & Automatic Reconnect

Flask must stay operational even when the MQTT broker is temporarily unreachable:

```python
client.reconnect_delay_set(min_delay=1, max_delay=30)
client.connect_async(host, port, keepalive=60)
client.loop_start()
```

- `connect_async()` does not block Flask startup when the broker is offline.
- `loop_start()` runs the network loop in a background daemon thread and automatically retries connections using `reconnect_delay_set()`.
- Call `client.loop_stop()` and `client.disconnect()` cleanly on shutdown.

## 4. Topic Filtering & Resilience

- Subscribe strictly to `group03/#`.
- Validate the incoming topic against allowed device topics (`group03/agriculture/field01`, `field02`, `field03`).
- Track diagnostics with thread-safe counters:
  - `status`: `"connecting"`, `"connected"`, `"reconnecting"`, `"connection_refused"`, `"stopped"`, `"disabled"`
  - `connected`: `bool`
  - `reconnect_count`: `int`
  - `messages_received`, `messages_valid`, `messages_invalid`, `messages_unsupported`, `messages_duplicate`
  - `last_error`: `str | None`
  - `last_message_at`: ISO-8601 UTC timestamp or `None`
