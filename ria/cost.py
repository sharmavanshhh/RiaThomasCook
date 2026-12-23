"""Cost of Gemini usage reports at Google's published paid prices (config/pricing.json).

Rule, applied per usageMetadata report:
  - prompt tokens itemised in promptTokensDetails are priced at that modality's input rate;
  - prompt tokens NOT itemised (promptTokenCount minus the itemised sum; ~2.2K per turn on
    gemini-4-live) are priced at the TEXT input rate;
  - response tokens itemised in responseTokensDetails at that modality's output rate;
    the un-itemised rest at the TEXT output rate;
  - thoughtsTokenCount and toolUsePromptTokenCount at the TEXT output / input rate.
A modality with no listed price falls back to the TEXT rate of the same side.
"""


def _rate(prices: dict, side: str, modality: str) -> float:
    table = prices[side]
    return table.get(modality, table["TEXT"])


def _itemised(details) -> list[tuple[str, int]]:
    return [(d.get("modality", "TEXT"), int(d.get("tokenCount", 0))) for d in details or []]


def report_cost(model: str, um: dict, pricing: dict) -> dict:
    prices = pricing["models"][model]
    out = {"input_usd": 0.0, "output_usd": 0.0}

    prompt_items = _itemised(um.get("promptTokensDetails"))
    prompt_rest = max(0, int(um.get("promptTokenCount", 0)) - sum(n for _, n in prompt_items))
    out["input_usd"] += sum(n * _rate(prices, "input", m) for m, n in prompt_items)
    out["input_usd"] += prompt_rest * _rate(prices, "input", "TEXT")
    out["input_usd"] += int(um.get("toolUsePromptTokenCount", 0)) * _rate(prices, "input", "TEXT")

    resp_items = _itemised(um.get("responseTokensDetails") or um.get("candidatesTokensDetails"))
    resp_total = int(um.get("responseTokenCount", um.get("candidatesTokenCount", 0)))
    resp_rest = max(0, resp_total - sum(n for _, n in resp_items))
    out["output_usd"] += sum(n * _rate(prices, "output", m) for m, n in resp_items)
    out["output_usd"] += resp_rest * _rate(prices, "output", "TEXT")
    out["output_usd"] += int(um.get("thoughtsTokenCount", 0)) * _rate(prices, "output", "TEXT")

    out = {k: v / 1e6 for k, v in out.items()}
    out["total_usd"] = out["input_usd"] + out["output_usd"]
    return out


def usage_cost(entries: list[dict], pricing: dict) -> float:
    """entries: [{"model": ..., "usageMetadata": {...}}, ...] as stored in call.json."""
    return sum(report_cost(e["model"], e["usageMetadata"], pricing)["total_usd"] for e in entries)
