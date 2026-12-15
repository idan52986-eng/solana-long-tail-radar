#!/usr/bin/env python3
"""Print today's Solana Long Tail recap from live CoinGecko data.

Usage:
    python3 scripts/recap.py            # plain-text recap
    python3 scripts/recap.py --thread   # X-thread version (one post per block)
    python3 scripts/recap.py --json     # JSON with text + thread

The recap is built by server.build_recap(), so the CLI and the dashboard
always tell the same story. No API key needed; set COINGECKO_API_KEY to
unlock the CoinGecko onchain endpoints (see ../.env.example).
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from server import build_recap  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description="Solana Long Tail daily recap")
    ap.add_argument("--thread", action="store_true", help="print the X-thread version")
    ap.add_argument("--json", action="store_true", help="print JSON")
    args = ap.parse_args()

    recap = build_recap()
    if args.json:
        print(json.dumps(recap, indent=2))
    elif args.thread:
        print("\n\n".join(f"({i + 1}/{len(recap['thread'])}) {post}"
                          for i, post in enumerate(recap["thread"])))
    else:
        print(recap["text"])


if __name__ == "__main__":
    main()
