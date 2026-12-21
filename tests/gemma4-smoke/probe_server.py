# -*- coding: utf-8 -*-
"""Quick probe of llama-server multimodal endpoint (verification only)."""
import base64, json, sys, urllib.request, os

BASE = "http://127.0.0.1:18080"
ASSETS = os.path.join(os.path.dirname(__file__), "assets")

def data_url(path, mime):
    with open(path, "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    return f"data:{mime};base64,{b64}"

def post(payload, timeout=300):
    req = urllib.request.Request(
        BASE + "/v1/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)

def image_test():
    payload = {
        "model": "gemma4",
        "temperature": 0,
        "max_tokens": 200,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "What exact code number is shown in the image? Name the colored shapes too. Answer briefly."},
                {"type": "image_url", "image_url": {"url": data_url(os.path.join(ASSETS, "code-image.png"), "image/png")}},
            ],
        }],
    }
    d = post(payload)
    print("IMAGE RESPONSE:")
    print(d["choices"][0]["message"]["content"])
    print("usage:", d.get("usage"))

def audio_test():
    with open(os.path.join(ASSETS, "code-audio.wav"), "rb") as f:
        b64 = base64.b64encode(f.read()).decode()
    payload = {
        "model": "gemma4",
        "temperature": 0,
        "max_tokens": 200,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "Listen to the audio. What verification code (digits) is spoken? Answer briefly."},
                {"type": "input_audio", "input_audio": {"data": b64, "format": "wav"}},
            ],
        }],
    }
    d = post(payload)
    print("AUDIO RESPONSE:")
    print(d["choices"][0]["message"]["content"])
    print("usage:", d.get("usage"))

if __name__ == "__main__":
    kind = sys.argv[1] if len(sys.argv) > 1 else "image"
    if kind == "image":
        image_test()
    elif kind == "audio":
        audio_test()
