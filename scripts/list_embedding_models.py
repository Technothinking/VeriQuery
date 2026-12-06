import os

import httpx
from dotenv import load_dotenv

load_dotenv()
r = httpx.get(
    "https://generativelanguage.googleapis.com/v1beta/models",
    params={"key": os.environ["GEMINI_API_KEY"], "pageSize": 200},
    timeout=30,
)
r.raise_for_status()
for m in r.json().get("models", []):
    methods = m.get("supportedGenerationMethods", [])
    if any("embed" in x.lower() for x in methods):
        print("gemini/" + m["name"].removeprefix("models/"), "| methods:", ", ".join(methods))
