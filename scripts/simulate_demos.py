"""Interactive live demo runner for all 5 KubeSentinel AI recruiter scenarios."""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def post_json(url: str, payload: dict) -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=8) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="KubeSentinel AI Live Demo Trigger")
    parser.add_argument(
        "demo",
        choices=["self-healing", "oom", "latency", "load-hpa", "finops"],
        help="Which demonstration scenario to execute",
    )
    parser.add_argument("--agent-url", default="http://localhost:8000")
    parser.add_argument("--inventory-url", default="http://localhost:8001")
    parser.add_argument("--namespace", default="dev")
    parser.add_argument("--workload", default="inventory-service")
    args = parser.parse_args()

    try:
        if args.demo == "self-healing":
            print("[Demo 1] Triggering CrashLoopBackOff investigation on dev/inventory-service...")
            res = post_json(f"{args.agent_url}/api/incidents/simulate", {"alert_type": "CrashLoopBackOff", "namespace": args.namespace, "workload": args.workload})
            print(json.dumps(res, indent=2))
        elif args.demo == "oom":
            print("[Demo 2] Triggering OOMKilled investigation...")
            res = post_json(f"{args.agent_url}/api/incidents/simulate", {"alert_type": "OOMKilled", "namespace": args.namespace, "workload": args.workload})
            print(json.dumps(res, indent=2))
        elif args.demo == "latency":
            print("[Demo 3] Injecting 1500ms latency into inventory-service & triggering AI RCA...")
            post_json(f"{args.inventory_url}/api/chaos/latency", {"latency_ms": 1500, "force_500": False})
            res = post_json(f"{args.agent_url}/api/incidents/simulate", {"alert_type": "HighAPILatency", "namespace": args.namespace, "workload": args.workload})
            print(json.dumps(res, indent=2))
        elif args.demo == "load-hpa":
            print("[Demo 4] Triggering 20s CPU spike on inventory-service to trigger Kubernetes HPA...")
            res = post_json(f"{args.inventory_url}/api/chaos/cpu-spike?seconds=20", {})
            print(json.dumps(res, indent=2))
        elif args.demo == "finops":
            print("[Demo 5] Generating AI FinOps rightsizing & GCP budget report...")
            res = get_json(f"{args.agent_url}/api/finops/report")
            print(json.dumps(res, indent=2))
        return 0
    except urllib.error.URLError as exc:
        print(f"Error reaching KubeSentinel service: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
