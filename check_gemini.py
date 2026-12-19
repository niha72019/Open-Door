"""Checks that your laptop can talk to Google Gemini.

Run:  python check_gemini.py
"""
import os

from dotenv import load_dotenv
from google import genai

load_dotenv()
model = "gemini-3.5-flash-lite"  # gemini-3.6-flash never answered when we tried it

key = os.getenv("GEMINI_API_KEY")
if not key:
    raise SystemExit("No key found. Put GEMINI_API_KEY=... in a file called .env")

print(f"Asking {model}...")
try:
    # Kept in a variable so it isn't closed early. Gives up after 60 seconds (60,000 ms).
    client = genai.Client(api_key=key, http_options={"timeout": 60_000})
    reply = client.models.generate_content(model=model, contents="Say hello in five words.")
    print("IT WORKS:", reply.text)
except Exception as error:
    print("DID NOT WORK. Copy this line:", type(error).__name__, "-", error)
