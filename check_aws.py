"""Checks that your laptop can talk to Amazon Bedrock.

Run:  python check_aws.py
"""
import os

import boto3
from dotenv import load_dotenv

load_dotenv()
region = os.getenv("AWS_REGION", "us-east-1")
model = os.getenv("MODEL_ID", "global.amazon.nova-2-lite-v1:0")

if not os.getenv("AWS_BEARER_TOKEN_BEDROCK"):
    raise SystemExit("No key found. Put AWS_BEARER_TOKEN_BEDROCK=... in a file called .env")

print(f"Asking {model} in {region}...")
try:
    reply = boto3.client("bedrock-runtime", region_name=region).converse(
        modelId=model,
        messages=[{"role": "user", "content": [{"text": "Say hello in five words."}]}],
    )
    words = [part["text"] for part in reply["output"]["message"]["content"] if "text" in part]
    print("IT WORKS:", " ".join(words))
except Exception as error:
    print("DID NOT WORK. Copy this line:", type(error).__name__, "-", error)
