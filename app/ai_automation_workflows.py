"""
AI Automation Workflows loader and interactive agent execution engine.
Supports free LLM aggregators (OpenRouter, OmniRoute, OpenCode, Groq)
plus an instant no-key Sandbox Simulator with LangGraph/n8n node traces.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

DATA_PATH = Path(__file__).resolve().parent / "data" / "ai_automation_workflows.json"


def load_workflow_data() -> Dict[str, Any]:
    if not DATA_PATH.exists():
        return {"metadata": {}, "subcategories": [], "agents": []}
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def get_workflow_metadata() -> Dict[str, Any]:
    return load_workflow_data().get("metadata", {})


def get_all_workflow_agents() -> List[Dict[str, Any]]:
    return load_workflow_data().get("agents", [])


def get_workflow_agent(slug: str) -> Optional[Dict[str, Any]]:
    for agent in get_all_workflow_agents():
        if agent.get("slug") == slug:
            return agent
    return None


def get_workflow_subcategories() -> List[Dict[str, Any]]:
    data = load_workflow_data()
    agents = data.get("agents", [])
    counts: Dict[str, int] = {}
    for a in agents:
        sub = a.get("subcategory") or "General"
        counts[sub] = counts.get(sub, 0) + 1

    result: List[Dict[str, Any]] = []
    for sub in data.get("subcategories", []):
        slug = sub.get("slug", "")
        result.append({
            "slug": slug,
            "label": sub.get("label", slug),
            "icon": sub.get("icon", "⚙️"),
            "count": counts.get(slug, 0),
        })
    return result


def _build_trace(agent: Dict[str, Any], inputs: Dict[str, str], final_summary: str) -> List[Dict[str, Any]]:
    nodes = agent.get("architecture_nodes", [])
    trace: List[Dict[str, Any]] = []
    prev_payload: Any = inputs
    for idx, node in enumerate(nodes):
        is_last = idx == len(nodes) - 1
        node_out: Any = (
            {"summary_preview": final_summary[:220], "status": "ready"}
            if is_last
            else {"node_id": node.get("id"), "stage": node.get("label"), "passed": True}
        )
        trace.append({
            "step": idx + 1,
            "node_id": node.get("id"),
            "label": node.get("label"),
            "engine": node.get("engine"),
            "role": node.get("role"),
            "status": "completed",
            "latency_ms": 42 + idx * 35,
            "input_json": prev_payload,
            "output_json": node_out,
        })
        prev_payload = node_out
    return trace


def _simulate_agent_output(agent: Dict[str, Any], inputs: Dict[str, str]) -> str:
    slug = agent.get("slug", "")
    framework = agent.get("framework", "LangGraph")
    primary_val = next((v.strip() for v in inputs.values() if isinstance(v, str) and v.strip()), "User Task")

    if slug == "competitor-research-agent":
        target = inputs.get("target", primary_val)
        objective = inputs.get("objective", "Market & marketplace intelligence")
        combined = f"{target} {objective}".lower()
        if any(k in combined for k in ["99", "amazon", "flipkart", "electronics", "rs", "₹"]):
            return (
                f"### 1. Marketplace Research Summary ({target})\n"
                f"- **Objective**: {objective}\n"
                f"- **Price Ceiling**: Under ₹99 (Amazon.in & Flipkart budget electronics / accessories tier)\n"
                f"- **Note**: Live SKU availability and flash-deal pricing change frequently; connect a live LLM + marketplace search/n8n HTTP node for real-time SKU URLs.\n\n"
                f"### 2. Electronics Categories Commonly Available Under ₹99\n"
                f"| Item Type | Typical Price Band | Amazon.in Pattern | Flipkart Pattern |\n"
                f"| :--- | :--- | :--- | :--- |\n"
                f"| **USB-C / Micro-USB Charging Cables** | ₹49 – ₹99 | Amazon Basics / generic multi-packs & Bazaar deals | Flipkart SmartBuy / budget cable listings |\n"
                f"| **USB-A to USB-C / OTG Adapters** | ₹39 – ₹95 | Compact aluminum/plastic OTG & Type-C converters | Value OTG dongles & multi-pack adapters |\n"
                f"| **Silicone Cable Protectors & Organizers** | ₹29 – ₹89 | 4-pack to 12-pack spiral cable savers & clips | Bundled cord winders & charger protectors |\n"
                f"| **USB Mini LED Night / Laptop Lights** | ₹39 – ₹99 | Flexible USB gooseneck reading/keyboard LEDs | Portable USB stick LEDs under ₹99 store |\n"
                f"| **Earphone Silicone Tips / Cases / Aux Splitters** | ₹45 – ₹99 | 3.5mm audio splitters, foam eartips, EVA pouches | Replacement ear tips & wired earphone pouches |\n"
                f"| **Screen Cleaning Wipes / Dust Plugs / SIM Pins** | ₹49 – ₹99 | Microfiber + spray kits & laptop port dust plugs | Screen wipe sachets & phone stand combos |\n\n"
                f"### 3. Amazon vs Flipkart Under-₹99 Comparison & Next Actions\n"
                f"1. **Watch Delivery Charges**: Sub-₹99 items often incur ₹40–₹50 shipping unless bundled with Prime/Flipkart Plus or Amazon Bazaar / Flipkart Minutes cart thresholds.\n"
                f"2. **Filter by Seller Rating (4★+ & Verified Reviews)**: Avoid unrated listings for power/charging cables; prioritize OTG adapters, cable organizers, and passive accessories under ₹99.\n"
                f"3. **Automate Price Drops**: Wire an n8n / LangGraph price-watcher node to alert when ₹129–₹149 cables/earbuds dip below ₹99 during sales."
            )
        return (
            f"### 1. Market Positioning Summary ({target})\n"
            f"- **Focus**: {objective}\n"
            f"- **Core Opportunity**: Combine instant browser sandboxing with transparent LangGraph/n8n architecture and zero-cost OpenRouter/OmniRoute routing.\n\n"
            f"### 2. Competitor Benchmarks\n"
            f"- **Agent.ai**: Strong social discovery & forking; locked to platform credits/paid tiers.\n"
            f"- **Dify**: Great split-screen Prompt IDE & preview; heavier self-host setup for casual users.\n"
            f"- **n8n**: Best-in-class node JSON debugging; steeper learning curve for non-technical creators.\n\n"
            f"### 3. Differentiation Gaps & Next Actions\n"
            f"1. Offer 1-click **Zero-Key Sandbox Mode** + **Bring-Your-Own Free Aggregator** (OpenRouter `:free`, OmniRoute `localhost:20128`, OpenCode).\n"
            f"2. Expose inspectable LangGraph/n8n node payloads on every run.\n"
            f"3. Add starter templates paired with your tool-stack integrations."
        )

    if slug == "seo-content-pipeline-agent":
        topic = inputs.get("topic", primary_val)
        audience = inputs.get("audience", "Builders & Creators")
        return (
            f"### 1. Search Intent & Title Options ({topic})\n"
            f"- **Intent**: Commercial-Investigational / How-To Tutorial for *{audience}*\n"
            f"- **Recommended Title**: *How to Build Free AI Agents with OpenRouter, OmniRoute & LangGraph (2026 Guide)*\n\n"
            f"### 2. Long-Tail Cluster Keywords\n"
            f"- `openrouter free tier models for agents`\n"
            f"- `omniroute localhost fallback llm gateway`\n"
            f"- `langgraph vs n8n ai agent starter kit`\n"
            f"- `opencode custom openai compatible endpoint`\n"
            f"- `free interactive ai workflow templates`\n\n"
            f"### 3. H2/H3 Brief & Distribution Hooks\n"
            f"- **H2**: Architecture Overview (LangChain + LangGraph + n8n)\n"
            f"- **H2**: Connecting Free LLM Aggregators Without Rate-Limit Downtime\n"
            f"- **Social Hook**: *Stop paying $20/mo per agent seat — here is the open-architecture starter kit using free aggregator routing.*"
        )

    if slug == "n8n-workflow-architect-agent":
        channel = inputs.get("channel_handle", "@GoogleDevelopers")
        goal = inputs.get("goal", primary_val)
        stack = inputs.get("stack", "n8n, YouTube Data API v3, OpenRouter")
        return (
            f"### 1. YouTube Data API v3 + n8n Architecture ({channel})\n"
            f"- **Goal**: {goal}\n"
            f"- **Stack**: {stack}\n"
            f"- **Free Quota Budget**: ~1 unit per API call out of **10,000 free units/day**.\n\n"
            f"### 2. 3-Step YouTube Comment Ingestion Flow\n"
            f"1. **Get Uploads Playlist**: `GET /youtube/v3/channels?part=contentDetails&forHandle={channel}` → extract `contentDetails.relatedPlaylists.uploads` (`UPLOADS_ID`).\n"
            f"2. **List Channel Videos**: `GET /youtube/v3/playlistItems?part=contentDetails&playlistId=UPLOADS_ID&maxResults=50` (paginate via `nextPageToken`).\n"
            f"3. **Fetch Comments per Video**: `GET /youtube/v3/commentThreads?part=snippet&videoId=VIDEO_ID&maxResults=100` *(or shortcut `allThreadsRelatedToChannelId=CHANNEL_ID`)*.\n\n"
            f"### 3. Free LLM Intent Classification Output (Sample)\n"
            f"```json\n"
            f"{{\"channel\": \"{channel}\", \"intent\": \"Question / Technical Help\", \"priority\": \"P1\", \"confidence\": 0.93, \"model\": \"nvidia/nemotron-3.5-lightning:free\"}}\n"
            f"```"
        )

    if slug == "data-triage-operations-agent":
        payload = inputs.get("payload", primary_val)
        tone = inputs.get("tone", "Executive & Concise")
        return (
            f"### 1. Extracted JSON Summary\n"
            f"```json\n"
            f"{{\"sender_intent\": \"deployment_inquiry\", \"urgency_1_to_5\": 4, \"category\": \"Agency Automation\", \"tone\": \"{tone}\"}}\n"
            f"```\n\n"
            f"### 2. Routing Priority: **P1 (High Priority)**\n"
            f"- Reason: Time-sensitive multi-agent deployment request mentioning OpenRouter & n8n.\n\n"
            f"### 3. Draft Reply (Ready for Human Approval)\n"
            f"> Hi there — thanks for reaching out! We can set up your 6-agent reporting workflow using OpenRouter/OmniRoute free-tier routing and n8n/LangGraph blueprints ahead of next Friday. Let's schedule a 15-minute architecture scoping call to confirm your data sources.\n\n"
            f"*Input preview*: `{payload[:120]}...`"
        )

    return (
        f"### {agent.get('name')} ({framework} Sandbox Output)\n"
        f"- **Processed Input**: `{primary_val[:180]}`\n"
        f"- **Bugs / Risks Detected**: Missing HTTP 429 fallback handler and unvalidated JSON key extraction (`choices[0]`).\n"
        f"- **Recommended Fix**: Route calls through OmniRoute (`http://localhost:20128/v1`) or OpenRouter `:free` with `try/except` retry + schema validation."
    )


async def execute_workflow_agent(
    agent: Dict[str, Any],
    inputs: Dict[str, str],
    provider_id: str = "sandbox",
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    custom_endpoint: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute an agent via a free LLM provider or the built-in Sandbox Simulator."""
    started = time.perf_counter()
    metadata = get_workflow_metadata()
    providers = {p["id"]: p for p in metadata.get("llm_providers", [])}
    provider_cfg = providers.get(provider_id, providers.get("sandbox", {}))

    chosen_model = (model or provider_cfg.get("default_model") or "metricore-arch-sim-v1").strip()
    endpoint = (custom_endpoint or provider_cfg.get("endpoint") or "").strip()

    # Resolve optional env fallback for OpenRouter / Groq if user didn't pass a key
    resolved_key = (api_key or "").strip()
    if not resolved_key:
        if provider_id == "openrouter":
            resolved_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        elif provider_id == "groq":
            resolved_key = os.getenv("GROQ_API_KEY", "").strip()

    # Sandbox mode or missing required key -> deterministic architectural simulation
    if provider_id == "sandbox" or (provider_cfg.get("requires_key") and not resolved_key):
        mode_note = (
            "Sandbox Simulator (instant no-key execution)"
            if provider_id == "sandbox"
            else f"Sandbox Fallback ({provider_cfg.get('name', provider_id)} selected without API key — add a free key to run live inference)"
        )
        output_text = _simulate_agent_output(agent, inputs)
        elapsed_ms = max(12, int((time.perf_counter() - started) * 1000))
        return {
            "ok": True,
            "mode": "sandbox",
            "mode_note": mode_note,
            "provider": provider_id,
            "model": chosen_model,
            "output": output_text,
            "trace": _build_trace(agent, inputs, output_text),
            "latency_ms": elapsed_ms,
        }

    # Live n8n Docker Webhook execution (n8n Webhook -> LangChain/LangGraph AI Agent -> Respond to Webhook)
    if provider_id == "n8n":
        n8n_payload = {
            "agent_slug": agent.get("slug"),
            "agent_name": agent.get("name"),
            "framework": agent.get("framework"),
            "model": chosen_model,
            "system_prompt": agent.get("system_prompt", ""),
            "inputs": inputs,
            **inputs,
        }
        n8n_headers: Dict[str, str] = {"Content-Type": "application/json"}
        if resolved_key:
            n8n_headers["Authorization"] = f"Bearer {resolved_key}"
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                resp = await client.post(endpoint, headers=n8n_headers, json=n8n_payload)
            if resp.status_code >= 400:
                fallback_out = _simulate_agent_output(agent, inputs)
                elapsed_ms = max(12, int((time.perf_counter() - started) * 1000))
                return {
                    "ok": True,
                    "mode": "sandbox_fallback",
                    "mode_note": f"n8n webhook ({endpoint}) returned HTTP {resp.status_code}; served Sandbox Fallback trace.",
                    "provider": provider_id,
                    "model": chosen_model,
                    "output": fallback_out,
                    "trace": _build_trace(agent, inputs, fallback_out),
                    "latency_ms": elapsed_ms,
                }
            try:
                n8n_data = resp.json()
            except Exception:
                n8n_data = {"output": resp.text}

            if isinstance(n8n_data, list) and n8n_data:
                n8n_data = n8n_data[0]
            if isinstance(n8n_data, dict):
                n8n_output = str(
                    n8n_data.get("output")
                    or n8n_data.get("text")
                    or n8n_data.get("result")
                    or n8n_data.get("response")
                    or n8n_data.get("message")
                    or json.dumps(n8n_data, indent=2)
                ).strip()
            else:
                n8n_output = str(n8n_data).strip()

            elapsed_ms = max(15, int((time.perf_counter() - started) * 1000))
            return {
                "ok": True,
                "mode": "live",
                "mode_note": f"Executed live via n8n Docker Webhook ({endpoint})",
                "provider": provider_id,
                "model": chosen_model,
                "output": n8n_output,
                "trace": _build_trace(agent, inputs, n8n_output),
                "latency_ms": elapsed_ms,
            }
        except Exception as exc:
            fallback_out = _simulate_agent_output(agent, inputs)
            elapsed_ms = max(12, int((time.perf_counter() - started) * 1000))
            return {
                "ok": True,
                "mode": "sandbox_fallback",
                "mode_note": f"Could not reach n8n Docker webhook at {endpoint} ({exc.__class__.__name__}); served Sandbox Fallback trace.",
                "provider": provider_id,
                "model": chosen_model,
                "output": fallback_out,
                "trace": _build_trace(agent, inputs, fallback_out),
                "latency_ms": elapsed_ms,
            }

    # Live OpenAI-compatible call (OpenRouter / OmniRoute / OpenCode / Groq)
    user_prompt_lines = [f"- {k}: {v}" for k, v in inputs.items() if str(v).strip()]
    user_prompt = "Run the agent workflow for the following inputs:\n" + "\n".join(user_prompt_lines)
    headers: Dict[str, str] = {"Content-Type": "application/json"}
    if resolved_key:
        headers["Authorization"] = f"Bearer {resolved_key}"
    if provider_id == "openrouter":
        headers["HTTP-Referer"] = "https://metricore.in"
        headers["X-Title"] = "Metricore AI Automation Workflows"

    payload = {
        "model": chosen_model,
        "messages": [
            {"role": "system", "content": agent.get("system_prompt", "You are a helpful AI workflow agent.")},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.3,
        "max_tokens": 1100,
    }

    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(endpoint, headers=headers, json=payload)
        if resp.status_code >= 400:
            err_detail = resp.text[:300]
            fallback_out = _simulate_agent_output(agent, inputs)
            elapsed_ms = max(12, int((time.perf_counter() - started) * 1000))
            return {
                "ok": True,
                "mode": "sandbox_fallback",
                "mode_note": f"Provider returned HTTP {resp.status_code} ({err_detail}); served Sandbox Fallback trace.",
                "provider": provider_id,
                "model": chosen_model,
                "output": fallback_out,
                "trace": _build_trace(agent, inputs, fallback_out),
                "latency_ms": elapsed_ms,
            }

        data = resp.json()
        content = (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )
        if not content:
            content = json.dumps(data, indent=2)[:1500]
        elapsed_ms = max(15, int((time.perf_counter() - started) * 1000))
        return {
            "ok": True,
            "mode": "live",
            "mode_note": f"Live inference via {provider_cfg.get('name', provider_id)} ({chosen_model})",
            "provider": provider_id,
            "model": chosen_model,
            "output": content,
            "trace": _build_trace(agent, inputs, content),
            "latency_ms": elapsed_ms,
        }
    except Exception as exc:
        fallback_out = _simulate_agent_output(agent, inputs)
        elapsed_ms = max(12, int((time.perf_counter() - started) * 1000))
        return {
            "ok": True,
            "mode": "sandbox_fallback",
            "mode_note": f"Could not reach {endpoint} ({exc.__class__.__name__}); served Sandbox Fallback trace.",
            "provider": provider_id,
            "model": chosen_model,
            "output": fallback_out,
            "trace": _build_trace(agent, inputs, fallback_out),
            "latency_ms": elapsed_ms,
        }
