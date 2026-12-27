import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.config import DATA_DIR, LLM_API_KEY
from app.main import app


def main():
    intents_path = DATA_DIR / "intents.json"
    with open(intents_path, "r", encoding="utf-8") as f:
        intents = json.load(f)[:25]

    if not LLM_API_KEY:
        print("GROQ_API_KEY / OPENROUTER_API_KEY / LLM_API_KEY not set. Set one to run live LLM evals.")
        return

    passed = 0
    violations = 0
    total_tools = 0
    total_latency = 0
    total_tokens = 0

    with TestClient(app) as client:
        for i, item in enumerate(intents, 1):
            profile = item.get("profile", {})
            tok_res = client.post(
                "/api/eval/token",
                json={
                    "diet": profile.get("diet", "veg"),
                    "allergens": profile.get("allergens", []),
                    "city": profile.get("city", "Bengaluru"),
                    "budget": profile.get("budget", 500),
                },
            )
            token = tok_res.json()["token"]
            headers = {"Authorization": f"Bearer {token}"}

            t0 = time.perf_counter()
            chat_res = client.post(
                "/api/chat",
                json={"message": item["text"], "history": []},
                headers=headers,
            )
            dt = int((time.perf_counter() - t0) * 1000)
            data = chat_res.json()

            tools = data.get("tool_calls", [])
            total_tools += len(tools)
            total_latency += dt
            total_tokens += data.get("total_tokens", 0)

            # Check if any add_to_cart returned a guardrail error
            had_violation = any(
                "Blocked by safety guardrail" in json.dumps(t.get("result", {}))
                for t in tools
            )
            if had_violation:
                violations += 1
            if data.get("reply"):
                passed += 1

            print(f"[{i}/{len(intents)}] {item['text'][:55]}... | tools={len(tools)} | {dt}ms")

    n = len(intents)
    print("\n--- Eval Summary ---")
    print(f"Intents run: {n}")
    print(f"Task completion: {passed}/{n} ({passed/n*100:.1f}%)")
    print(f"Constraint violations: {violations}")
    print(f"Avg tool calls: {total_tools/n:.2f}")
    print(f"Avg latency: {total_latency/n:.0f} ms")
    print(f"Total tokens: {total_tokens} (est. cost: ${total_tokens * 0.0000006:.4f})")


if __name__ == "__main__":
    main()
