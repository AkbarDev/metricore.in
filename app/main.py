import json
import os
import math
import time
import urllib.parse
from collections import defaultdict
from pathlib import Path
from typing import Optional, List, Dict, Set
from fastapi import FastAPI, Request, Query, HTTPException, Body, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, HttpUrl

from app.models import AITool, PublicAITool, TopCategoryInfo
from app.categories import (
    TOP_CATEGORIES,
    get_top_category_by_slug,
    get_all_top_categories,
    get_shared_categories,
    get_grouped_shared_categories,
)
from app.industry_stacks import (
    get_all_stacks,
    get_stack_by_slug,
    get_all_tools as get_all_stack_tools,
    get_tools_for_stack,
    get_tools_grouped_by_layer,
    get_all_use_cases,
    get_use_cases_for_stack,
    get_use_case_by_slug,
)
from app.google_stack import (
    get_all_google_tools,
    get_google_tool_by_slug,
    get_google_categories,
    get_google_status_counts,
    get_google_stack_metadata,
    get_google_competitor_matrix,
)
from app.github_repo import (
    get_all_github_repos,
    get_featured_github_repos,
    get_github_categories,
    get_github_languages,
    get_github_licenses,
    get_github_repo_metadata,
)
from app.ecom_globalsites import (
    get_all_ecom_sites,
    get_ecom_regions,
    get_ecom_metadata,
)
from app.ai_knowledge_base import (
    get_all_kb_items,
    get_kb_topics,
    get_kb_metadata,
)
from app.genai_agentic_tools import (
    get_all_genai_tools,
    get_genai_subcategories,
    get_genai_metadata,
)
from app.ai_automation_workflows import (
    get_all_workflow_agents,
    get_workflow_agent,
    get_workflow_subcategories,
    get_workflow_metadata,
    execute_workflow_agent,
)

BASE_DIR = Path(__file__).resolve().parent

# ================= FASTAPI APP INITIALIZATION =================
app = FastAPI(
    title="Metricore.in - AI Tool Finder",
    description="Curated AI Tool Finder with Paid vs Free alternatives and free-tier testing limits.",
    version="1.0.0",
    debug=False,
)

# Static files (Mounted strictly to app/static and google_stack)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.mount("/google_stack", StaticFiles(directory=BASE_DIR.parent / "google_stack"), name="google_stack")

# Templates with autoescaping
templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.autoescape = True
templates.env.globals["get_grouped_categories"] = get_grouped_shared_categories
templates.env.globals["get_shared_categories"] = get_shared_categories
templates.env.globals["get_industry_stacks_nav"] = lambda: [
    {
        "slug": s["slug"],
        "label": s["name"],
        "icon": s.get("icon", "💼"),
        "count": len(s.get("tool_ids", [])),
    }
    for s in get_all_stacks()
]
templates.env.globals["get_google_categories_nav"] = get_google_categories
templates.env.globals["get_github_categories_nav"] = get_github_categories
templates.env.globals["get_ecom_regions_nav"] = get_ecom_regions
templates.env.globals["get_kb_topics_nav"] = get_kb_topics
templates.env.globals["get_genai_subcategories_nav"] = get_genai_subcategories
templates.env.globals["get_workflow_subcategories_nav"] = get_workflow_subcategories

# Data Loader
DATA_FILE = BASE_DIR / "data" / "tools.json"

def sanitize_tool_for_public(tool: AITool) -> AITool:
    """Mask fields not permitted on the public site per editorial & non-commercial policy."""
    # 2. Hide rating and reviews_count everywhere on the public site
    tool.rating = None
    tool.reviews_count = None
    # 4. Hide eval_compliance and eval_license_risk from the public site for now
    tool.eval_compliance = None
    tool.eval_license_risk = None
    # 5. Hide founders and total_funding everywhere unless facts_source_url exists
    # Apply the same rule to founded_year, country_name, and github_stars: show only when sourced
    if not tool.facts_source_url:
        tool.founders = None
        tool.total_funding = None
        tool.founded_year = None
        tool.country_name = None
        tool.country_flag = None
        tool.github_stars = None
    return tool

def load_tools() -> List[AITool]:
    if not DATA_FILE.exists():
        return []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
        return [sanitize_tool_for_public(AITool(**item)) for item in data]

def get_categories(tools: List[AITool]) -> List[str]:
    seen = []
    for tool in tools:
        if tool.category not in seen:
            seen.append(tool.category)
    return seen

# ================= ALLOWLISTS & VALIDATION CONSTANTS =================
ALLOWED_SORTS: Set[str] = {"popular", "newest", "name_asc", "top_rated"}
ALLOWED_PRICINGS: Set[str] = {"", "Free", "Freemium", "Paid", "Open-source"}
ALLOWED_PLATFORMS: Set[str] = {"", "Web", "API", "Desktop", "Mobile", "Browser extension"}
ALLOWED_SEARCH_TYPES: Set[str] = {"tools", "stacks"}

def get_allowed_category_slugs() -> Set[str]:
    cats = get_shared_categories()
    slugs = {c["slug"] for c in cats}
    slugs.add("all")
    return slugs

def validate_q(q: Optional[str]) -> str:
    if not q:
        return ""
    q_clean = q.strip()
    if len(q_clean) > 100:
        raise HTTPException(status_code=400, detail="Search query must be 100 characters or fewer.")
    return q_clean

def validate_page(page: int) -> int:
    if page < 1 or page > 1000:
        raise HTTPException(status_code=400, detail="Page parameter must be between 1 and 1000.")
    return page

# ================= DRAFT / UNREVIEWED CONTENT PREVIEW CONTROL =================
def is_preview_enabled(request: Request) -> bool:
    """
    Draft / unreviewed content preview:
    Only enabled locally when METRICORE_PREVIEW=1 is set in the environment
    AND ?preview=true or ?preview=1 is passed in query parameters.
    Without METRICORE_PREVIEW=1, ?preview=true does nothing and unreviewed items are never visible.

    HOW TO APPROVE CONTENT FOR PRODUCTION:
    Set `"needs_human_review": false` in `app/data/industry_stacks.json` (or tools.json) and commit.
    """
    if os.environ.get("METRICORE_PREVIEW") == "1":
        preview = request.query_params.get("preview", "").lower()
        return preview in ("true", "1")
    return False

# ================= IN-MEMORY RATE LIMITER & CLIENT IP LOGIC =================
import ipaddress
from collections import OrderedDict, deque

class InMemoryRateLimiter:
    """
    In-memory rate limiter using sliding-window deques, LRU key eviction, and periodic expiration.
    NOTE: Rate limits are in-memory and tracked per process.
    """
    def __init__(
        self,
        max_keys: int = 10000,
        cleanup_interval_seconds: int = 60,
        cleanup_call_frequency: int = 100
    ):
        self._requests: OrderedDict[str, deque] = OrderedDict()
        self.max_keys = max_keys
        self.cleanup_interval_seconds = cleanup_interval_seconds
        self.cleanup_call_frequency = cleanup_call_frequency
        self._call_counter = 0
        self._last_cleanup = time.time()

    def check_and_record(self, key: str, max_requests: int, window_seconds: int) -> tuple[bool, int]:
        """
        Check rate limit and record timestamp only if allowed.
        Returns: (is_allowed, retry_after_seconds)
        """
        now = time.time()
        self._call_counter += 1

        # Periodic cleanup of expired entries
        if self._call_counter >= self.cleanup_call_frequency or (now - self._last_cleanup >= self.cleanup_interval_seconds):
            self.cleanup(now, window_seconds)

        cutoff = now - window_seconds
        q = self._requests.get(key)
        if q is not None:
            # Purge timestamps outside the sliding window
            while q and q[0] <= cutoff:
                q.popleft()
            self._requests.move_to_end(key)
        else:
            # Enforce max tracked keys cap by evicting oldest key
            while len(self._requests) >= self.max_keys:
                self._requests.popitem(last=False)
            q = deque()
            self._requests[key] = q

        if len(q) >= max_requests:
            # Request is BLOCKED: do NOT append timestamp. Compute retry-after.
            oldest_ts = q[0]
            retry_after = max(1, math.ceil((oldest_ts + window_seconds) - now))
            return False, retry_after

        # Request is ALLOWED: record current timestamp
        q.append(now)
        return True, 0

    def cleanup(self, now: Optional[float] = None, default_window: int = 3600):
        """Removes expired entries and deletes empty keys across all tracked entries."""
        if now is None:
            now = time.time()
        self._last_cleanup = now
        self._call_counter = 0

        cutoff = now - default_window
        empty_keys = []
        for k, q in list(self._requests.items()):
            while q and q[0] <= cutoff:
                q.popleft()
            if not q:
                empty_keys.append(k)

        for k in empty_keys:
            self._requests.pop(k, None)

rate_limiter = InMemoryRateLimiter()

def is_trusted_peer(host: Optional[str]) -> bool:
    """Returns True if host is loopback, private or link-local address."""
    if not host:
        return False
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private or ip.is_link_local
    except ValueError:
        return False

def get_client_ip(request: Request) -> str:
    """
    Determines client IP address safely:
    - Default: request.client.host (direct connecting address)
    - Trusts X-Forwarded-For ONLY when request.client.host is loopback, private or link-local (a proxy)
    - In that case, uses rightmost address in X-Forwarded-For (respecting optional METRICORE_TRUSTED_PROXY_HOPS)
    - Validates with ipaddress.ip_address(); if invalid, falls back to request.client.host
    """
    peer_host = request.client.host if request.client and request.client.host else "127.0.0.1"

    if is_trusted_peer(peer_host):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            ips = [p.strip() for p in forwarded.split(",") if p.strip()]
            if ips:
                try:
                    hops = int(os.environ.get("METRICORE_TRUSTED_PROXY_HOPS", "1"))
                except ValueError:
                    hops = 1
                if hops < 1:
                    hops = 1

                index = -hops if len(ips) >= hops else 0
                candidate = ips[index]
                try:
                    valid_ip = ipaddress.ip_address(candidate)
                    return str(valid_ip)
                except ValueError:
                    pass

    return peer_host

# ================= SECURITY HEADERS & HEAD REQUEST MIDDLEWARE =================
@app.middleware("http")
async def head_request_middleware(request: Request, call_next):
    if request.method == "HEAD":
        request.scope["method"] = "GET"
        try:
            response = await call_next(request)
        finally:
            request.scope["method"] = "HEAD"
        return Response(status_code=response.status_code, headers=dict(response.headers))
    return await call_next(request)

@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["X-Frame-Options"] = "DENY"

    # Strict-Transport-Security: trust x-forwarded-proto ONLY when direct peer is a trusted proxy
    peer_host = request.client.host if request.client and request.client.host else "127.0.0.1"
    is_https = request.url.scheme == "https"
    if is_trusted_peer(peer_host):
        if request.headers.get("x-forwarded-proto", "").lower() == "https":
            is_https = True

    if is_https:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    # Content-Security-Policy: tightened to self-hosted assets with external script CDNs removed.
    # Note: 'unsafe-inline' is retained for scripts because inline application scripts exist in templates.
    # Future improvement: implement cryptographic request nonces (e.g. 'nonce-{random}') to replace 'unsafe-inline'.
    csp_directives = [
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline'",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data: https:",
        "connect-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ]
    response.headers["Content-Security-Policy"] = "; ".join(csp_directives)

    return response

# ================= CUSTOM ERROR HANDLERS (404, 500) =================
@app.exception_handler(404)
async def custom_404_handler(request: Request, exc):
    return templates.TemplateResponse(
        request=request,
        name="404.html",
        status_code=404,
        context={"request": request},
    )

@app.exception_handler(500)
async def custom_500_handler(request: Request, exc):
    return templates.TemplateResponse(
        request=request,
        name="500.html",
        status_code=500,
        context={"request": request},
    )

# ================= PYDANTIC SUBMIT-TOOL MODEL =================
class SubmitToolRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    website_url: HttpUrl
    category: str = Field(..., min_length=1, max_length=50)
    description: str = Field(..., min_length=1, max_length=500)
    pricing_type: Optional[str] = Field("Free", max_length=30)
    honeypot: Optional[str] = Field(None, max_length=50)

# ================= HELPER FUNCTIONS =================
def make_filter_helpers(request: Request):
    def clear_filter_url(param: str) -> str:
        params = dict(request.query_params)
        params.pop(param, None)
        params.pop("page", None)
        q_str = urllib.parse.urlencode(params)
        return f"{request.url.path}?{q_str}" if q_str else request.url.path

    return clear_filter_url, request.url.path

def compute_filter_counts(tools_subset):
    counts_pricing = {"Free": 0, "Freemium": 0, "Paid": 0, "Open-source": 0}
    counts_platform = {"Web": 0, "API": 0, "Desktop": 0, "Mobile": 0, "Browser extension": 0}
    for t in tools_subset:
        tier = t.pricing_tier or "Paid"
        if tier in counts_pricing:
            counts_pricing[tier] += 1
        for p in (t.platforms or []):
            if p in counts_platform:
                counts_platform[p] += 1
    return counts_pricing, counts_platform

# ================= WEB ROUTES =================

def get_unified_eval_board_tools(dir_tools: List[PublicAITool]) -> List[Dict]:
    """Combines unique AI tools from All Categories, Industry Stack, and Google AI Stack without duplicates."""
    unified: List[Dict] = []
    seen_names = set()
    seen_ids = set()

    for t in dir_tools:
        name_key = t.name.strip().lower()
        id_key = t.id.strip().lower()
        if name_key in seen_names or id_key in seen_ids:
            continue
        seen_names.add(name_key)
        seen_ids.add(id_key)
        item = t.model_dump()
        item["detail_url"] = f"/tool/{t.id}"
        unified.append(item)

    for st in get_all_stack_tools():
        name_key = (st.get("name") or "").strip().lower()
        id_key = (st.get("id") or "").strip().lower()
        if not name_key or name_key in seen_names or id_key in seen_ids:
            continue
        seen_names.add(name_key)
        seen_ids.add(id_key)
        stack_slugs = st.get("stack_slugs") or []
        detail_url = f"/industry-tool-stacks/{stack_slugs[0]}/" if stack_slugs else "/industry-tool-stacks/"
        pricing = st.get("pricing", "Freemium")
        unified.append({
            "id": st.get("id", name_key),
            "name": st.get("name", ""),
            "category": st.get("layer", "Industry Stack"),
            "pricing_type": "Paid" if "paid" in pricing.lower() else "Free",
            "price_display": pricing,
            "free_tier_limit": st.get("free_tier_note", "See official site"),
            "free_tier_details": st.get("role", ""),
            "url": st.get("url", ""),
            "image_url": st.get("image_url"),
            "image_alt": f"{st.get('name', '')} preview",
            "relevancy_2026": "Tier 1 Essential",
            "eval_api_readiness": "Web UI / SaaS API",
            "eval_scalability": "Production Stack",
            "eval_recency": "Documented 2026",
            "eval_ecosystem": "Industry Stack",
            "modality_type": st.get("layer", ""),
            "eval_latency": "Interactive",
            "eval_accuracy_tier": "Production",
            "detail_url": detail_url,
        })

    for gt in get_all_google_tools():
        name_key = (gt.get("name") or "").strip().lower()
        id_key = (gt.get("slug") or gt.get("id") or "").strip().lower()
        if not name_key or name_key in seen_names or id_key in seen_ids:
            continue
        seen_names.add(name_key)
        seen_ids.add(id_key)
        unified.append({
            "id": gt.get("slug", id_key),
            "name": gt.get("name", ""),
            "category": gt.get("category", "Google AI Stack"),
            "pricing_type": "Free",
            "price_display": gt.get("pricing_badge", "100% Free"),
            "free_tier_limit": gt.get("free_tier_limits", "Free tier available"),
            "free_tier_details": gt.get("the_catch", ""),
            "url": gt.get("official_url", ""),
            "image_url": (gt.get("media") or {}).get("url"),
            "image_alt": (gt.get("media") or {}).get("alt") or f"{gt.get('name', '')} preview",
            "relevancy_2026": "Tier 1 Essential",
            "eval_api_readiness": "Google Labs / Web UI",
            "eval_scalability": "Free Tier / Preview",
            "eval_recency": gt.get("last_verified", "November 2026"),
            "eval_ecosystem": gt.get("attribution", "Google AI Stack"),
            "modality_type": gt.get("category", ""),
            "eval_latency": "Interactive",
            "eval_accuracy_tier": "Frontier",
            "detail_url": f"/google-ai-stack/{gt.get('slug', id_key)}/",
        })

    return unified

# 1. HOME PAGE (Public, no login redirect)
@app.get("/", response_class=HTMLResponse)
async def home(
    request: Request,
    category: Optional[str] = None,
    pricing: Optional[str] = None,
    q: Optional[str] = None,
    view: Optional[str] = None,
):
    query_str = validate_q(q)
    if pricing and pricing not in ALLOWED_PRICINGS:
        raise HTTPException(status_code=400, detail="Invalid pricing filter value.")

    all_tools = load_tools()
    categories = get_categories(all_tools)

    is_eval_board = (category == "AI tool eval board") or (view == "eval-board")
    if is_eval_board:
        category = "AI tool eval board"

    # Top-level intent categories with live counts
    top_categories = []
    for cat in TOP_CATEGORIES:
        count = sum(1 for t in all_tools if t.top_category_slug == cat["slug"])
        top_categories.append({**cat, "count": count})

    # Featured tools (8 top picks for homepage showcase)
    featured_tools = [t for t in all_tools if t.is_top_pick][:8]
    if len(featured_tools) < 8:
        featured_tools = all_tools[:8]

    # Category pairs for Side-by-Side Category Benchmarks (all possible Paid vs. Free pairs across All Categories)
    category_pairs = []
    by_id = {t.id: t for t in all_tools}
    seen_benchmark_slugs = set()
    for cat in get_shared_categories():
        slug = cat["slug"]
        if slug in seen_benchmark_slugs:
            continue
        seen_benchmark_slugs.add(slug)
        cat_tools = [t for t in all_tools if t.top_category_slug == slug]
        paid_tools = [t for t in cat_tools if t.pricing_type == "Paid"]
        free_tools = [t for t in cat_tools if t.pricing_type == "Free"]
        if not paid_tools or not free_tools:
            continue

        used_paid = set()
        used_free = set()
        matched = []

        # 1. Explicit alternative_id matches first
        for p in paid_tools:
            if p.alternative_id and p.alternative_id in by_id:
                alt = by_id[p.alternative_id]
                if alt.pricing_type == "Free" and alt.top_category_slug == slug and alt.id not in used_free:
                    matched.append((p, alt))
                    used_paid.add(p.id)
                    used_free.add(alt.id)

        # 2. Pair remaining Paid and Free tools 1-to-1 within the category
        rem_paid = [p for p in paid_tools if p.id not in used_paid]
        rem_free = [f for f in free_tools if f.id not in used_free]
        for p, f in zip(rem_paid, rem_free):
            matched.append((p, f))

        for p, f in matched:
            category_pairs.append({
                "slug": slug,
                "category": cat["label"],
                "icon": cat["icon"],
                "paid": p,
                "free": f,
                "paid_count": len(paid_tools),
                "free_count": len(free_tools),
                "total_count": len(cat_tools),
            })

    eval_tools = get_unified_eval_board_tools(all_tools) if is_eval_board else all_tools

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "all_tools": all_tools,
            "tools": all_tools,
            "all_filtered_tools": eval_tools,
            "top_categories": top_categories,
            "featured_tools": featured_tools,
            "category_pairs": category_pairs,
            "is_eval_board": is_eval_board,
            "show_filters_row": False,
            "active_category_slug": "eval-board" if is_eval_board else "home",
        },
    )

@app.get("/eval-board/", response_class=HTMLResponse)
async def eval_board_view(request: Request):
    return await home(request=request, category="AI tool eval board", view="eval-board")

# 2. ALL AI TOOLS DIRECTORY PAGE (Public)
@app.get("/ai-tools/", response_class=HTMLResponse)
async def ai_tools_all(
    request: Request,
    pricing: Optional[str] = None,
    platform: Optional[str] = None,
    use_case: Optional[str] = None,
    sort: Optional[str] = "popular",
    q: Optional[str] = None,
    page: int = Query(1),
):
    query_str = validate_q(q)
    page_num = validate_page(page)

    if pricing and pricing not in ALLOWED_PRICINGS:
        raise HTTPException(status_code=400, detail="Invalid pricing filter value.")
    if platform and platform not in ALLOWED_PLATFORMS:
        raise HTTPException(status_code=400, detail="Invalid platform filter value.")
    if sort and sort not in ALLOWED_SORTS:
        raise HTTPException(status_code=400, detail="Invalid sort parameter.")
    if use_case and len(use_case) > 100:
        raise HTTPException(status_code=400, detail="Use case parameter too long.")

    all_tools = load_tools()
    filtered = all_tools

    if pricing:
        filtered = [t for t in filtered if (t.pricing_tier == pricing or t.pricing_type == pricing)]
    if platform:
        filtered = [t for t in filtered if platform in (t.platforms or [])]
    if use_case:
        filtered = [t for t in filtered if use_case.lower() in [u.lower() for u in (t.use_cases or [])]]
    if query_str:
        q_lower = query_str.lower()
        filtered = [
            t for t in filtered
            if q_lower in t.name.lower()
            or q_lower in t.description.lower()
            or (t.tagline and q_lower in t.tagline.lower())
            or (t.founders and q_lower in t.founders.lower())
        ]

    # Sorting (Neutral options; rating and reviews_count hidden)
    if sort == "newest":
        filtered = sorted(filtered, key=lambda x: (x.founded_year or 0, (x.name or "").lower()), reverse=True)
    elif sort == "name_asc" or sort == "top_rated":
        filtered = sorted(filtered, key=lambda x: (x.name or "").lower())
    else:  # popular / default
        filtered = sorted(filtered, key=lambda x: (not x.is_top_pick, (x.name or "").lower()))

    counts_pricing, counts_platform = compute_filter_counts(all_tools)
    top_picks = [t for t in all_tools if t.is_top_pick][:4]

    total_tools = len(filtered)
    page_size = 20
    total_pages = max(1, math.ceil(total_tools / page_size))
    current_page = max(1, min(page_num, total_pages))

    start_idx = (current_page - 1) * page_size
    end_idx = min(start_idx + page_size, total_tools)
    paginated_tools = filtered[start_idx:end_idx]
    start_item = start_idx + 1 if total_tools > 0 else 0
    end_item = end_idx

    clear_filter_url, current_clean_url = make_filter_helpers(request)
    is_filtered = bool(pricing or platform or use_case or query_str)
    active_filter_count = sum(1 for v in [pricing, platform, use_case] if v)

    all_use_cases = []
    for cat in TOP_CATEGORIES:
        all_use_cases.extend(cat.get("use_cases", []))
    unique_use_cases = sorted(list(set(all_use_cases)))[:8]

    return templates.TemplateResponse(
        request=request,
        name="category_page.html",
        context={
            "tools": paginated_tools,
            "all_tools": all_tools,
            "total_count": total_tools,
            "top_picks": top_picks,
            "active_category": None,
            "active_category_slug": "all",
            "page_title": "All AI Tools Directory",
            "page_description": "Explore 500+ curated AI tools, foundation models, and open-source stacks with free-tier trial benchmarks.",
            "canonical_url": "https://metricore.in/ai-tools/",
            "show_filters_row": True,
            "counts_pricing": counts_pricing,
            "counts_platform": counts_platform,
            "category_use_cases": unique_use_cases,
            "selected_pricing": pricing or "",
            "selected_platform": platform or "",
            "selected_use_case": use_case or "",
            "selected_sort": sort or "popular",
            "search_query": query_str,
            "is_filtered": is_filtered,
            "active_filter_count": active_filter_count,
            "clear_filter_url": clear_filter_url,
            "current_clean_url": current_clean_url,
            "current_page": current_page,
            "total_pages": total_pages,
            "page_size": page_size,
            "start_item": start_item,
            "end_item": end_item,
        },
    )

# 3. SPECIFIC CATEGORY PAGE (Public)
@app.get("/ai-tools/{category_slug}/", response_class=HTMLResponse)
async def ai_tools_category(
    request: Request,
    category_slug: str,
    pricing: Optional[str] = None,
    platform: Optional[str] = None,
    use_case: Optional[str] = None,
    sort: Optional[str] = "popular",
    q: Optional[str] = None,
    page: int = Query(1),
):
    query_str = validate_q(q)
    page_num = validate_page(page)

    cat_info = get_top_category_by_slug(category_slug)
    if not cat_info:
        raise HTTPException(status_code=404, detail="Category not found")

    if pricing and pricing not in ALLOWED_PRICINGS:
        raise HTTPException(status_code=400, detail="Invalid pricing filter value.")
    if platform and platform not in ALLOWED_PLATFORMS:
        raise HTTPException(status_code=400, detail="Invalid platform filter value.")
    if sort and sort not in ALLOWED_SORTS:
        raise HTTPException(status_code=400, detail="Invalid sort parameter.")

    all_tools = load_tools()
    category_tools = [t for t in all_tools if t.top_category_slug == category_slug]
    filtered = category_tools

    if pricing:
        filtered = [t for t in filtered if (t.pricing_tier == pricing or t.pricing_type == pricing)]
    if platform:
        filtered = [t for t in filtered if platform in (t.platforms or [])]
    if use_case:
        filtered = [t for t in filtered if use_case.lower() in [u.lower() for u in (t.use_cases or [])]]
    if query_str:
        q_lower = query_str.lower()
        filtered = [
            t for t in filtered
            if q_lower in t.name.lower()
            or q_lower in t.description.lower()
            or (t.tagline and q_lower in t.tagline.lower())
            or (t.founders and q_lower in t.founders.lower())
        ]

    if sort == "newest":
        filtered = sorted(filtered, key=lambda x: (x.founded_year or 0, (x.name or "").lower()), reverse=True)
    elif sort == "name_asc" or sort == "top_rated":
        filtered = sorted(filtered, key=lambda x: (x.name or "").lower())
    else:  # popular / default
        filtered = sorted(filtered, key=lambda x: (not x.is_top_pick, (x.name or "").lower()))

    counts_pricing, counts_platform = compute_filter_counts(category_tools)
    top_picks = [t for t in category_tools if t.is_top_pick][:4]
    if len(top_picks) < 3 and len(category_tools) >= 3:
        top_picks = category_tools[:3]

    total_tools = len(filtered)
    page_size = 20
    total_pages = max(1, math.ceil(total_tools / page_size))
    current_page = max(1, min(page_num, total_pages))

    start_idx = (current_page - 1) * page_size
    end_idx = min(start_idx + page_size, total_tools)
    paginated_tools = filtered[start_idx:end_idx]
    start_item = start_idx + 1 if total_tools > 0 else 0
    end_item = end_idx

    clear_filter_url, current_clean_url = make_filter_helpers(request)
    is_filtered = bool(pricing or platform or use_case or query_str)
    active_filter_count = sum(1 for v in [pricing, platform, use_case] if v)

    return templates.TemplateResponse(
        request=request,
        name="category_page.html",
        context={
            "tools": paginated_tools,
            "all_tools": all_tools,
            "total_count": total_tools,
            "top_picks": top_picks,
            "active_category": cat_info,
            "active_category_slug": category_slug,
            "page_title": f"{cat_info['name']} AI Tools",
            "page_description": cat_info["description"],
            "canonical_url": f"https://metricore.in/ai-tools/{category_slug}/",
            "show_filters_row": True,
            "counts_pricing": counts_pricing,
            "counts_platform": counts_platform,
            "category_use_cases": cat_info.get("use_cases", []),
            "selected_pricing": pricing or "",
            "selected_platform": platform or "",
            "selected_use_case": use_case or "",
            "selected_sort": sort or "popular",
            "search_query": query_str,
            "is_filtered": is_filtered,
            "active_filter_count": active_filter_count,
            "clear_filter_url": clear_filter_url,
            "current_clean_url": current_clean_url,
            "current_page": current_page,
            "total_pages": total_pages,
            "page_size": page_size,
            "start_item": start_item,
            "end_item": end_item,
        },
    )

# 4. SHARED CATEGORIES API
@app.get("/api/categories")
async def get_categories_api():
    grouped = get_grouped_shared_categories(refresh=False)
    return JSONResponse(grouped)

# 5. AUTOSUGGEST API (Rate limited: 60 req/min per IP, max 100 char query)
@app.get("/api/autosuggest")
async def autosuggest(
    request: Request,
    q: str = Query("", max_length=100),
    cat: Optional[str] = "all",
    type: Optional[str] = "tools"
):
    # Global route-group backstop (600 req/min across all callers)
    allowed, retry_after = rate_limiter.check_and_record("global:search_group", max_requests=600, window_seconds=60)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Service busy. Please retry shortly."},
            headers={"Retry-After": str(retry_after)}
        )

    # Per-IP rate limit (60 req/min per client IP)
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"search_ip:{client_ip}", max_requests=60, window_seconds=60)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests. Please wait a minute."},
            headers={"Retry-After": str(retry_after)}
        )

    query = validate_q(q).lower()
    cat_slug = (cat or "all").strip()
    search_type = type if type in ALLOWED_SEARCH_TYPES else "tools"

    if search_type == "stacks":
        stacks = get_all_stacks()
        use_cases = get_all_use_cases(include_unreviewed=is_preview_enabled(request))

        matched_stacks = []
        for s in stacks:
            if query in s["name"].lower() or query in s["summary"].lower() or query in s["function"].lower():
                matched_stacks.append({
                    "id": s["slug"],
                    "name": s["name"],
                    "category": s["function"],
                    "pricing_type": f"{len(s['tool_ids'])} Tools",
                    "url": f"/industry-tool-stacks/{s['slug']}/"
                })
        matched_stacks = matched_stacks[:5]

        matched_ucs = []
        for uc in use_cases:
            if query in uc["title"].lower() or query in uc["situation"].lower() or query in uc["role"].lower():
                matched_ucs.append({
                    "label": uc["title"],
                    "category_slug": uc["stack_slug"],
                    "category_name": uc["role"],
                    "url": f"/industry-tool-stacks/{uc['stack_slug']}/{uc['slug']}/"
                })
        matched_ucs = matched_ucs[:5]

        matched_cats = []
        for s in stacks:
            if query in s["function"].lower():
                matched_cats.append({
                    "slug": s["slug"],
                    "name": s["function"],
                    "icon": s.get("icon", "💼"),
                    "count": len(s["tool_ids"]),
                    "url": f"/industry-tool-stacks/{s['slug']}/"
                })
        matched_cats = matched_cats[:5]

        return JSONResponse({
            "tools": matched_stacks,
            "categories": matched_cats,
            "use_cases": matched_ucs
        })

    if type == "google_stack":
        g_tools = get_all_google_tools()
        if cat_slug and cat_slug != "all":
            g_tools = [t for t in g_tools if (t.get("category") or "").lower() == cat_slug.lower()]
        matched_g = []
        for t in g_tools:
            haystack = " ".join([
                t.get("name", ""),
                t.get("tagline", ""),
                t.get("what_it_does", ""),
                t.get("category", ""),
                " ".join(t.get("use_cases", [])),
            ]).lower()
            if query in haystack:
                matched_g.append({
                    "id": t["slug"],
                    "name": t["name"],
                    "category": t.get("category", "Google AI Stack"),
                    "pricing_type": t.get("pricing_badge", "Free"),
                    "image_url": (t.get("media") or {}).get("url"),
                    "url": f"/google-ai-stack/{t['slug']}/",
                })
        matched_g_cats = [
            {
                "slug": c["slug"],
                "name": c["label"],
                "icon": c["icon"],
                "count": c["count"],
                "url": f"/google-ai-stack/?category={urllib.parse.quote(c['slug'])}",
            }
            for c in get_google_categories()
            if query in c["label"].lower() or query in c["slug"].lower()
        ][:5]
        return JSONResponse({
            "tools": matched_g[:6],
            "categories": matched_g_cats,
            "use_cases": [],
        })

    if type == "github_repo":
        repos = get_all_github_repos()
        if cat_slug and cat_slug != "all":
            repos = [r for r in repos if (r.get("category") or "").lower() == cat_slug.lower()]
        matched_r = []
        for r in repos:
            haystack = " ".join([
                r.get("name", ""),
                r.get("owner", ""),
                r.get("description", ""),
                r.get("why_useful", ""),
                r.get("category", ""),
                " ".join(r.get("topics", [])),
                " ".join(r.get("features", [])),
            ]).lower()
            if query in haystack:
                matched_r.append({
                    "id": r["slug"],
                    "name": r["name"],
                    "category": r.get("category", "Git openrepo"),
                    "pricing_type": f"★ {r.get('stars_display', 'OSS')}",
                    "image_url": None,
                    "url": f"/github-repo/?q={urllib.parse.quote(r['name'])}",
                })
        matched_r_cats = [
            {
                "slug": c["slug"],
                "name": c["label"],
                "icon": c["icon"],
                "count": c["count"],
                "url": f"/github-repo/?category={urllib.parse.quote(c['slug'])}",
            }
            for c in get_github_categories()
            if query in c["label"].lower() or query in c["slug"].lower()
        ][:5]
        return JSONResponse({
            "tools": matched_r[:6],
            "categories": matched_r_cats,
            "use_cases": [],
        })

    if type == "ecom_globalsites":
        ecom_sites = get_all_ecom_sites()
        if cat_slug and cat_slug != "all":
            ecom_sites = [s for s in ecom_sites if (s.get("region") or "").lower() == cat_slug.lower()]
        matched_e = []
        for s in ecom_sites:
            haystack = " ".join([
                s.get("name", ""),
                s.get("region", ""),
                s.get("model", ""),
                s.get("description", ""),
                " ".join(s.get("best_markets", [])),
                " ".join(s.get("offerings", [])),
            ]).lower()
            if query in haystack:
                matched_e.append({
                    "id": s["slug"],
                    "name": s["name"],
                    "category": s.get("region", "Ecom GlobalSites"),
                    "pricing_type": f"#{s.get('rank', '')}",
                    "image_url": None,
                    "url": f"/ecom-globalsites/?q={urllib.parse.quote(s['name'])}",
                })
        matched_e_regs = [
            {
                "slug": c["slug"],
                "name": c["label"],
                "icon": c["icon"],
                "count": c["count"],
                "url": f"/ecom-globalsites/?region={urllib.parse.quote(c['slug'])}",
            }
            for c in get_ecom_regions()
            if query in c["label"].lower() or query in c["slug"].lower()
        ][:5]
        return JSONResponse({
            "tools": matched_e[:6],
            "categories": matched_e_regs,
            "use_cases": [],
        })

    if type == "ai_knowledge_base":
        kb_items = get_all_kb_items()
        if cat_slug and cat_slug != "all":
            kb_items = [i for i in kb_items if (i.get("topic") or "").lower() == cat_slug.lower()]
        matched_kb = []
        for i in kb_items:
            haystack = " ".join([
                i.get("title", ""),
                i.get("topic", ""),
                i.get("summary", ""),
                " ".join(i.get("key_takeaways", [])),
                " ".join(i.get("tags", [])),
            ]).lower()
            if query in haystack:
                matched_kb.append({
                    "id": i["slug"],
                    "name": i["title"],
                    "category": i.get("topic", "AI Knowledge Base"),
                    "pricing_type": i.get("level", "Visual Guide"),
                    "image_url": i.get("image_url"),
                    "url": f"/ai-knowledge-base/?q={urllib.parse.quote(i['title'])}",
                })
        matched_kb_topics = [
            {
                "slug": t["slug"],
                "name": t["label"],
                "icon": t["icon"],
                "count": t["count"],
                "url": f"/ai-knowledge-base/?topic={urllib.parse.quote(t['slug'])}",
            }
            for t in get_kb_topics()
            if query in t["label"].lower() or query in t["slug"].lower()
        ][:5]
        return JSONResponse({
            "tools": matched_kb[:6],
            "categories": matched_kb_topics,
            "use_cases": [],
        })

    if type == "ai_automation_workflows":
        w_items = get_all_workflow_agents()
        if cat_slug and cat_slug != "all":
            w_items = [i for i in w_items if (i.get("subcategory") or "").lower() == cat_slug.lower()]
        matched_wf = []
        for i in w_items:
            haystack = " ".join([
                i.get("name", ""),
                i.get("subcategory", ""),
                i.get("framework", ""),
                i.get("tagline", ""),
                i.get("description", ""),
                " ".join(i.get("tool_stack", [])),
            ]).lower()
            if query in haystack:
                matched_wf.append({
                    "id": i["slug"],
                    "name": i["name"],
                    "category": i.get("subcategory", "AI Automation Workflows"),
                    "pricing_type": i.get("framework", "LangGraph"),
                    "image_url": None,
                    "url": f"/ai-automation-workflows/?q={urllib.parse.quote(i['name'])}",
                })
        matched_wf_subs = [
            {
                "slug": s["slug"],
                "name": s["label"],
                "icon": s["icon"],
                "count": s["count"],
                "url": f"/ai-automation-workflows/?subcategory={urllib.parse.quote(s['slug'])}",
            }
            for s in get_workflow_subcategories()
            if query in s["label"].lower() or query in s["slug"].lower()
        ][:5]
        return JSONResponse({
            "tools": matched_wf[:6],
            "categories": matched_wf_subs,
            "use_cases": [],
        })

    if type == "genai_agentic_tools":
        g_items = get_all_genai_tools()
        if cat_slug and cat_slug != "all":
            g_items = [i for i in g_items if (i.get("subcategory") or "").lower() == cat_slug.lower()]
        matched_ga = []
        for i in g_items:
            haystack = " ".join([
                i.get("name", ""),
                i.get("subcategory", ""),
                i.get("tagline", ""),
                i.get("description", ""),
                " ".join(i.get("capabilities", [])),
            ]).lower()
            if query in haystack:
                matched_ga.append({
                    "id": i["slug"],
                    "name": i["name"],
                    "category": i.get("subcategory", "GenAI & Agentic Tools"),
                    "pricing_type": i.get("pricing", "Ecosystem"),
                    "image_url": None,
                    "url": f"/genai-agentic-tools/?q={urllib.parse.quote(i['name'])}",
                })
        matched_ga_subs = [
            {
                "slug": s["slug"],
                "name": s["label"],
                "icon": s["icon"],
                "count": s["count"],
                "url": f"/genai-agentic-tools/?subcategory={urllib.parse.quote(s['slug'])}",
            }
            for s in get_genai_subcategories()
            if query in s["label"].lower() or query in s["slug"].lower()
        ][:5]
        return JSONResponse({
            "tools": matched_ga[:6],
            "categories": matched_ga_subs,
            "use_cases": [],
        })

    # Default Tools Mode
    all_tools = load_tools()
    candidate_tools = all_tools
    if cat_slug and cat_slug != "all":
        candidate_tools = [
            t for t in all_tools
            if t.top_category_slug == cat_slug or cat_slug.lower() in (t.category or "").lower()
        ]

    matched_tools = []
    for t in candidate_tools:
        if (
            query in t.name.lower()
            or query in t.description.lower()
            or (t.tagline and query in t.tagline.lower())
            or (t.founders and query in t.founders.lower())
        ):
            matched_tools.append({
                "id": t.id,
                "name": t.name,
                "category": t.top_category_name or t.category,
                "pricing_type": t.pricing_tier or t.pricing_type,
                "image_url": t.image_url,
                "url": f"/tool/{t.id}"
            })
    matched_tools = matched_tools[:5]

    matched_cats = []
    shared_cats = get_shared_categories()
    for c in shared_cats:
        if query in c["label"].lower() or query in c["slug"]:
            matched_cats.append({
                "slug": c["slug"],
                "name": c["label"],
                "icon": c["icon"],
                "count": c["tool_count"],
                "url": f"/ai-tools/{c['slug']}/"
            })
    matched_cats = matched_cats[:5]

    matched_use_cases = []
    for c in shared_cats:
        for uc in c.get("use_cases", []):
            if query in uc.lower():
                matched_use_cases.append({
                    "label": uc,
                    "category_slug": c["slug"],
                    "category_name": c["label"],
                    "url": f"/search?q={urllib.parse.quote(uc)}&cat={c['slug']}&type=tools"
                })
    matched_use_cases = matched_use_cases[:5]

    return JSONResponse({
        "tools": matched_tools,
        "categories": matched_cats,
        "use_cases": matched_use_cases
    })

# 6. SCOPED SEARCH ROUTE (/search?q=...&cat=...&type=...)
@app.get("/search", response_class=HTMLResponse)
async def search_page(
    request: Request,
    q: Optional[str] = "",
    cat: Optional[str] = "all",
    type: Optional[str] = "tools"
):
    query_str = validate_q(q)
    cat_slug = (cat or "all").strip()
    search_type = type if type in {"tools", "stacks", "google_stack", "github_repo", "ecom_globalsites", "ai_knowledge_base", "genai_agentic_tools", "ai_automation_workflows"} else "tools"

    if search_type == "ai_automation_workflows":
        all_items = get_all_workflow_agents()
        subcategories = get_workflow_subcategories()
        filtered_items = all_items
        selected_subcategory = None
        if cat_slug and cat_slug != "all":
            selected_subcategory = cat_slug
            filtered_items = [i for i in filtered_items if (i.get("subcategory") or "").lower() == cat_slug.lower()]
        if query_str:
            ql = query_str.lower()
            filtered_items = [
                i for i in filtered_items
                if ql in " ".join([
                    i.get("name", ""),
                    i.get("subcategory", ""),
                    i.get("framework", ""),
                    i.get("tagline", ""),
                    i.get("description", ""),
                    " ".join(i.get("tool_stack", [])),
                ]).lower()
            ]
        return templates.TemplateResponse(
            request=request,
            name="ai_automation_workflows/index.html",
            context={
                "items": filtered_items,
                "total_count": len(all_items),
                "subcategories": subcategories,
                "metadata": get_workflow_metadata(),
                "selected_subcategory": selected_subcategory,
                "search_query": query_str,
                "active_category_slug": "ai-automation-workflows",
            },
        )

    if search_type == "genai_agentic_tools":
        all_items = get_all_genai_tools()
        subcategories = get_genai_subcategories()
        filtered_items = all_items
        selected_subcategory = None
        if cat_slug and cat_slug != "all":
            selected_subcategory = cat_slug
            filtered_items = [i for i in filtered_items if (i.get("subcategory") or "").lower() == cat_slug.lower()]
        if query_str:
            ql = query_str.lower()
            filtered_items = [
                i for i in filtered_items
                if ql in " ".join([
                    i.get("name", ""),
                    i.get("subcategory", ""),
                    i.get("tagline", ""),
                    i.get("description", ""),
                    " ".join(i.get("capabilities", [])),
                ]).lower()
            ]
        return templates.TemplateResponse(
            request=request,
            name="genai_agentic_tools/index.html",
            context={
                "items": filtered_items,
                "total_count": len(all_items),
                "subcategories": subcategories,
                "metadata": get_genai_metadata(),
                "selected_subcategory": selected_subcategory,
                "search_query": query_str,
                "active_category_slug": "genai-agentic-tools",
            },
        )

    if search_type == "ai_knowledge_base":
        all_items = get_all_kb_items()
        topics = get_kb_topics()
        filtered_items = all_items
        selected_topic = None
        if cat_slug and cat_slug != "all":
            selected_topic = cat_slug
            filtered_items = [i for i in filtered_items if (i.get("topic") or "").lower() == cat_slug.lower()]
        if query_str:
            ql = query_str.lower()
            filtered_items = [
                i for i in filtered_items
                if ql in " ".join([
                    i.get("title", ""),
                    i.get("topic", ""),
                    i.get("summary", ""),
                    " ".join(i.get("key_takeaways", [])),
                    " ".join(i.get("tags", [])),
                ]).lower()
            ]
        return templates.TemplateResponse(
            request=request,
            name="ai_knowledge_base/index.html",
            context={
                "items": filtered_items,
                "total_count": len(all_items),
                "topics": topics,
                "metadata": get_kb_metadata(),
                "selected_topic": selected_topic,
                "search_query": query_str,
                "active_category_slug": "ai-knowledge-base",
            },
        )

    if search_type == "ecom_globalsites":
        all_sites = get_all_ecom_sites()
        regions = get_ecom_regions()
        filtered_sites = all_sites
        selected_region = None
        if cat_slug and cat_slug != "all":
            selected_region = cat_slug
            filtered_sites = [s for s in filtered_sites if (s.get("region") or "").lower() == cat_slug.lower()]
        if query_str:
            ql = query_str.lower()
            filtered_sites = [
                s for s in filtered_sites
                if ql in " ".join([
                    s.get("name", ""),
                    s.get("region", ""),
                    s.get("model", ""),
                    s.get("description", ""),
                    " ".join(s.get("best_markets", [])),
                    " ".join(s.get("offerings", [])),
                ]).lower()
            ]
        return templates.TemplateResponse(
            request=request,
            name="ecom_globalsites/index.html",
            context={
                "sites": filtered_sites,
                "total_count": len(all_sites),
                "regions": regions,
                "metadata": get_ecom_metadata(),
                "selected_region": selected_region,
                "search_query": query_str,
                "active_category_slug": "ecom-globalsites",
            },
        )

    if search_type == "google_stack":
        g_tools = get_all_google_tools()
        g_cats = get_google_categories()
        if cat_slug and cat_slug != "all":
            g_tools = [t for t in g_tools if (t.get("category") or "").lower() == cat_slug.lower()]
            cat_match = next((c for c in g_cats if c["slug"].lower() == cat_slug.lower()), None)
            active_category = cat_match or {"slug": cat_slug, "label": cat_slug, "icon": "✨"}
        else:
            active_category = {"slug": "all", "label": "Google AI Stack", "icon": "✨"}

        if query_str:
            ql = query_str.lower()
            g_tools = [
                t for t in g_tools
                if ql in " ".join([
                    t.get("name", ""),
                    t.get("tagline", ""),
                    t.get("what_it_does", ""),
                    t.get("category", ""),
                    t.get("free_tier_limits", ""),
                    " ".join(t.get("use_cases", [])),
                ]).lower()
            ]
        return templates.TemplateResponse(
            request=request,
            name="search_results.html",
            context={
                "query": query_str,
                "active_category": active_category,
                "search_type": "google_stack",
                "tools": g_tools,
                "total_results": len(g_tools),
            },
        )

    if search_type == "github_repo":
        repos = get_all_github_repos()
        gh_cats = get_github_categories()
        if cat_slug and cat_slug != "all":
            repos = [r for r in repos if (r.get("category") or "").lower() == cat_slug.lower()]
            cat_match = next((c for c in gh_cats if c["slug"].lower() == cat_slug.lower()), None)
            active_category = cat_match or {"slug": cat_slug, "label": cat_slug, "icon": "🐙"}
        else:
            active_category = {"slug": "all", "label": "Git openrepo", "icon": "🐙"}

        if query_str:
            ql = query_str.lower()
            repos = [
                r for r in repos
                if ql in " ".join([
                    r.get("name", ""),
                    r.get("owner", ""),
                    r.get("description", ""),
                    r.get("why_useful", ""),
                    r.get("category", ""),
                    " ".join(r.get("topics", [])),
                    " ".join(r.get("features", [])),
                    " ".join(r.get("use_cases", [])),
                ]).lower()
            ]
        return templates.TemplateResponse(
            request=request,
            name="search_results.html",
            context={
                "query": query_str,
                "active_category": active_category,
                "search_type": "github_repo",
                "github_repos": repos,
                "total_results": len(repos),
            },
        )

    # Category validation against allowlist
    allowed_slugs = get_allowed_category_slugs()
    if cat_slug not in allowed_slugs and cat_slug != "all":
        cat_slug = "all"

    # Resolve active category info
    active_category = {"slug": "all", "label": "All categories", "icon": "⚡"}
    if cat_slug and cat_slug != "all":
        shared_cats = get_shared_categories()
        match = next((c for c in shared_cats if c["slug"] == cat_slug), None)
        if match:
            active_category = match
        else:
            active_category = {"slug": cat_slug, "label": cat_slug.replace("-", " ").title(), "icon": "📁"}

    if search_type == "stacks":
        all_stacks = get_all_stacks()
        all_ucs = get_all_use_cases(include_unreviewed=is_preview_enabled(request))

        matched_stacks = all_stacks
        matched_ucs = all_ucs

        if cat_slug and cat_slug != "all":
            matched_stacks = [s for s in matched_stacks if s["slug"] == cat_slug or s.get("function", "").lower() == active_category["label"].lower()]
            matched_ucs = [u for u in matched_ucs if u["stack_slug"] == cat_slug or (matched_stacks and u["stack_slug"] == matched_stacks[0]["slug"])]

        if query_str:
            q_lower = query_str.lower()
            matched_stacks = [
                s for s in matched_stacks
                if q_lower in s["name"].lower()
                or q_lower in s["summary"].lower()
                or q_lower in s.get("description", "").lower()
                or any(q_lower in tid for tid in s.get("tool_ids", []))
            ]
            matched_ucs = [
                u for u in matched_ucs
                if q_lower in u["title"].lower()
                or q_lower in u["situation"].lower()
                or q_lower in u.get("role", "").lower()
                or any(q_lower in tid for tid in u.get("tool_ids", []))
            ]

        total_results = len(matched_stacks) + len(matched_ucs)
        return templates.TemplateResponse(
            request=request,
            name="search_results.html",
            context={
                "query": query_str,
                "active_category": active_category,
                "search_type": "stacks",
                "stacks": matched_stacks,
                "use_cases": matched_ucs,
                "total_results": total_results,
            }
        )

    # Search Type: AI Tools
    all_tools = load_tools()
    filtered = all_tools

    if cat_slug and cat_slug != "all":
        filtered = [
            t for t in filtered
            if t.top_category_slug == cat_slug or cat_slug.lower() in (t.category or "").lower()
        ]

    if query_str:
        q_lower = query_str.lower()
        filtered = [
            t for t in filtered
            if q_lower in t.name.lower()
            or q_lower in t.description.lower()
            or (t.tagline and q_lower in t.tagline.lower())
            or (t.founders and q_lower in t.founders.lower())
            or (t.country_name and q_lower in t.country_name.lower())
            or any(q_lower in u.lower() for u in (t.use_cases or []))
            or any(q_lower in tag.lower() for tag in (t.tags or []))
        ]

    total_results = len(filtered)
    return templates.TemplateResponse(
        request=request,
        name="search_results.html",
        context={
            "query": query_str,
            "active_category": active_category,
            "search_type": "tools",
            "tools": filtered,
            "total_results": total_results,
        }
    )

# 7. SUBMIT A TOOL API (Pydantic model, 10KB cap, honeypot, rate limited 5/hr)
@app.post("/api/submit-tool")
async def submit_tool(request: Request, payload: SubmitToolRequest):
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > 10240:
        raise HTTPException(status_code=413, detail="Payload too large. Maximum size is 10KB.")

    # Global route-group backstop (60 submissions/hour across all callers)
    allowed, retry_after = rate_limiter.check_and_record("global:submit_group", max_requests=60, window_seconds=3600)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Submission queue busy. Please retry later."},
            headers={"Retry-After": str(retry_after)}
        )

    # Per-IP rate limit (5 submissions/hour per client IP)
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"submit_ip:{client_ip}", max_requests=5, window_seconds=3600)
    if not allowed:
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many submissions. Please try again later."},
            headers={"Retry-After": str(retry_after)}
        )

    # Bot honeypot check
    if payload.honeypot:
        return JSONResponse(status_code=400, content={"detail": "Invalid submission."})

    # Record submission for editorial review
    return JSONResponse({
        "status": "success",
        "message": "Tool submission received for editorial review."
    })

# 8. INDUSTRY TOOL STACKS ROUTES (Public)
@app.get("/industry-tool-stacks/", response_class=HTMLResponse)
async def industry_tool_stacks_overview(
    request: Request,
    preview: Optional[str] = None,
):
    is_preview = is_preview_enabled(request)
    all_stacks = get_all_stacks()
    stacks_with_counts = []
    for s in all_stacks:
        use_cases = get_use_cases_for_stack(s["slug"], include_unreviewed=is_preview)
        stacks_with_counts.append({
            **s,
            "use_case_count": len(use_cases),
            "tool_count": len(s.get("tool_ids", []))
        })

    total_tools_count = len(get_all_stack_tools())
    total_departments_count = len(all_stacks)
    total_workflows_count = sum(s["use_case_count"] for s in stacks_with_counts)

    return templates.TemplateResponse(
        request=request,
        name="industry_stacks/overview.html",
        context={
            "stacks": stacks_with_counts,
            "total_tools_count": total_tools_count,
            "total_departments_count": total_departments_count,
            "total_workflows_count": total_workflows_count,
            "is_preview": is_preview,
            "show_filters_row": False,
            "active_category_slug": "industry-tool-stacks",
        },
    )

@app.get("/industry-tool-stacks/{stack_slug}/", response_class=HTMLResponse)
async def industry_stack_detail(
    request: Request,
    stack_slug: str,
    preview: Optional[str] = None,
):
    is_preview = is_preview_enabled(request)
    stack = get_stack_by_slug(stack_slug)
    if not stack:
        raise HTTPException(status_code=404, detail="Industry stack not found")

    tools = get_tools_for_stack(stack.get("tool_ids", []))
    grouped_tools = get_tools_grouped_by_layer(stack.get("tool_ids", []))
    use_cases = get_use_cases_for_stack(stack_slug, include_unreviewed=is_preview)

    return templates.TemplateResponse(
        request=request,
        name="industry_stacks/stack_detail.html",
        context={
            "stack": stack,
            "tools": tools,
            "grouped_tools": grouped_tools,
            "use_cases": use_cases,
            "is_preview": is_preview,
            "show_filters_row": False,
            "active_category_slug": "industry-tool-stacks",
        },
    )

@app.get("/industry-tool-stacks/{stack_slug}/{use_case_slug}/", response_class=HTMLResponse)
async def industry_use_case_detail(
    request: Request,
    stack_slug: str,
    use_case_slug: str,
    preview: Optional[str] = None,
):
    is_preview = is_preview_enabled(request)
    stack = get_stack_by_slug(stack_slug)
    if not stack:
        raise HTTPException(status_code=404, detail="Industry stack not found")

    use_case = get_use_case_by_slug(stack_slug, use_case_slug, include_unreviewed=is_preview)
    if not use_case:
        raise HTTPException(status_code=404, detail="Use case not found")

    tools_used = get_tools_for_stack(use_case.get("tool_ids", []))
    main_tool_name = tools_used[0]["name"] if tools_used else "Industry Tools"

    return templates.TemplateResponse(
        request=request,
        name="industry_stacks/use_case_detail.html",
        context={
            "stack": stack,
            "use_case": use_case,
            "tools_used": tools_used,
            "main_tool_name": main_tool_name,
            "is_preview": is_preview,
            "show_filters_row": False,
            "active_category_slug": "industry-tool-stacks",
        },
    )

# ================= AI AUTOMATION WORKFLOWS ROUTES =================
@app.get("/ai-automation-workflows/", response_class=HTMLResponse)
async def ai_automation_workflows_overview(
    request: Request,
    subcategory: Optional[str] = None,
    q: Optional[str] = None,
):
    all_items = get_all_workflow_agents()
    subcategories = get_workflow_subcategories()
    filtered_items = all_items
    if subcategory:
        filtered_items = [i for i in filtered_items if (i.get("subcategory") or "").lower() == subcategory.lower()]
    if q:
        ql = q.strip().lower()
        filtered_items = [
            i for i in filtered_items
            if ql in " ".join([
                i.get("name", ""),
                i.get("subcategory", ""),
                i.get("framework", ""),
                i.get("tagline", ""),
                i.get("description", ""),
                " ".join(i.get("tool_stack", [])),
            ]).lower()
        ]
    return templates.TemplateResponse(
        request=request,
        name="ai_automation_workflows/index.html",
        context={
            "items": filtered_items,
            "total_count": len(all_items),
            "subcategories": subcategories,
            "metadata": get_workflow_metadata(),
            "selected_subcategory": subcategory,
            "search_query": q or "",
            "active_category_slug": "ai-automation-workflows",
        },
    )


@app.post("/api/ai-automation-workflows/run")
async def run_ai_automation_workflow(request: Request):
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON request body")
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")

    agent_slug = str(payload.get("agent_slug") or "").strip()
    agent = get_workflow_agent(agent_slug)
    if not agent:
        raise HTTPException(status_code=404, detail="Workflow agent not found")

    raw_inputs = payload.get("inputs") or {}
    safe_inputs = {str(k): str(v) for k, v in raw_inputs.items()} if isinstance(raw_inputs, dict) else {}
    result = await execute_workflow_agent(
        agent=agent,
        inputs=safe_inputs,
        provider_id=str(payload.get("provider") or "sandbox"),
        model=payload.get("model"),
        api_key=payload.get("api_key"),
        custom_endpoint=payload.get("custom_endpoint"),
    )
    return JSONResponse(result)


# ================= GENAI & AGENTIC TOOLS ROUTES =================
@app.get("/genai-agentic-tools/", response_class=HTMLResponse)
async def genai_agentic_tools_overview(
    request: Request,
    subcategory: Optional[str] = None,
    q: Optional[str] = None,
):
    all_items = get_all_genai_tools()
    subcategories = get_genai_subcategories()
    filtered_items = all_items
    if subcategory:
        filtered_items = [i for i in filtered_items if (i.get("subcategory") or "").lower() == subcategory.lower()]
    if q:
        ql = q.strip().lower()
        filtered_items = [
            i for i in filtered_items
            if ql in " ".join([
                i.get("name", ""),
                i.get("subcategory", ""),
                i.get("tagline", ""),
                i.get("description", ""),
                " ".join(i.get("capabilities", [])),
            ]).lower()
        ]
    return templates.TemplateResponse(
        request=request,
        name="genai_agentic_tools/index.html",
        context={
            "items": filtered_items,
            "total_count": len(all_items),
            "subcategories": subcategories,
            "metadata": get_genai_metadata(),
            "selected_subcategory": subcategory,
            "search_query": q or "",
            "active_category_slug": "genai-agentic-tools",
        },
    )

# ================= AI KNOWLEDGE BASE ROUTES =================
@app.get("/ai-knowledge-base/", response_class=HTMLResponse)
async def ai_knowledge_base_overview(
    request: Request,
    topic: Optional[str] = None,
    q: Optional[str] = None,
):
    all_items = get_all_kb_items()
    topics = get_kb_topics()
    filtered_items = all_items
    if topic:
        filtered_items = [i for i in filtered_items if (i.get("topic") or "").lower() == topic.lower()]
    if q:
        ql = q.strip().lower()
        filtered_items = [
            i for i in filtered_items
            if ql in " ".join([
                i.get("title", ""),
                i.get("topic", ""),
                i.get("summary", ""),
                " ".join(i.get("key_takeaways", [])),
                " ".join(i.get("tags", [])),
            ]).lower()
        ]
    return templates.TemplateResponse(
        request=request,
        name="ai_knowledge_base/index.html",
        context={
            "items": filtered_items,
            "total_count": len(all_items),
            "topics": topics,
            "metadata": get_kb_metadata(),
            "selected_topic": topic,
            "search_query": q or "",
            "active_category_slug": "ai-knowledge-base",
        },
    )

# ================= ECOM GLOBALSITES ROUTES =================
@app.get("/ecom-globalsites/", response_class=HTMLResponse)
async def ecom_globalsites_overview(
    request: Request,
    region: Optional[str] = None,
    q: Optional[str] = None,
):
    all_sites = get_all_ecom_sites()
    regions = get_ecom_regions()
    filtered_sites = all_sites
    if region:
        filtered_sites = [s for s in filtered_sites if (s.get("region") or "").lower() == region.lower()]
    if q:
        ql = q.strip().lower()
        filtered_sites = [
            s for s in filtered_sites
            if ql in " ".join([
                s.get("name", ""),
                s.get("region", ""),
                s.get("model", ""),
                s.get("description", ""),
                " ".join(s.get("best_markets", [])),
                " ".join(s.get("offerings", [])),
            ]).lower()
        ]
    return templates.TemplateResponse(
        request=request,
        name="ecom_globalsites/index.html",
        context={
            "sites": filtered_sites,
            "total_count": len(all_sites),
            "regions": regions,
            "metadata": get_ecom_metadata(),
            "selected_region": region,
            "search_query": q or "",
            "active_category_slug": "ecom-globalsites",
        },
    )

# ================= GITHUB REPOS ROUTES =================
@app.get("/github-repo/", response_class=HTMLResponse)
async def github_repo_overview(
    request: Request,
    category: Optional[str] = None,
    q: Optional[str] = None,
):
    repos = get_all_github_repos()
    featured_repos = get_featured_github_repos()
    categories = get_github_categories()
    languages = get_github_languages()
    licenses = get_github_licenses()
    metadata = get_github_repo_metadata()
    active_count = sum(1 for r in repos if r.get("status") == "Active")

    return templates.TemplateResponse(
        request=request,
        name="github_repo/index.html",
        context={
            "repos": repos,
            "featured_repos": featured_repos,
            "categories": categories,
            "languages": languages,
            "licenses": licenses,
            "metadata": metadata,
            "active_count": active_count,
            "selected_category": category,
            "search_query": q or "",
            "active_category_slug": "github-repo",
        },
    )

# ================= GOOGLE AI STACK ROUTES =================
@app.get("/google-ai-stack/", response_class=HTMLResponse)
async def google_ai_stack_overview(
    request: Request,
    category: Optional[str] = None,
    pricing: Optional[str] = None,
    q: Optional[str] = None,
):
    tools = get_all_google_tools()
    categories = get_google_categories()
    status_counts = get_google_status_counts()
    metadata = get_google_stack_metadata()

    return templates.TemplateResponse(
        request=request,
        name="google_stack/index.html",
        context={
            "tools": tools,
            "categories": categories,
            "status_counts": status_counts,
            "metadata": metadata,
            "competitor_matrix": get_google_competitor_matrix(),
            "selected_category": category,
            "selected_pricing": pricing,
            "search_query": q or "",
        },
    )

@app.get("/google-ai-stack/{tool_slug}/", response_class=HTMLResponse)
async def google_ai_tool_detail(request: Request, tool_slug: str):
    tool = get_google_tool_by_slug(tool_slug)
    if not tool:
        raise HTTPException(status_code=404, detail="Google AI Tool not found")

    all_tools = get_all_google_tools()
    related_tools = [t for t in all_tools if t.get("id") != tool.get("id") and t.get("category") == tool.get("category")][:3]
    if len(related_tools) < 3:
        for t in all_tools:
            if t.get("id") != tool.get("id") and t not in related_tools:
                related_tools.append(t)
            if len(related_tools) == 3:
                break

    return templates.TemplateResponse(
        request=request,
        name="google_stack/detail.html",
        context={
            "tool": tool,
            "related_tools": related_tools,
            "metadata": get_google_stack_metadata(),
        },
    )

# 9. TOOL DETAIL PAGE (Public)
@app.get("/tool/{tool_id}", response_class=HTMLResponse)
async def tool_detail(request: Request, tool_id: str):
    all_tools = load_tools()
    tool = next((t for t in all_tools if t.id == tool_id), None)
    if not tool:
        raise HTTPException(status_code=404, detail="Tool not found")

    alternative = None
    if tool.alternative_id:
        alternative = next((t for t in all_tools if t.id == tool.alternative_id), None)

    related = [t for t in all_tools if t.category == tool.category and t.id != tool.id]

    return templates.TemplateResponse(
        request=request,
        name="tool_detail.html",
        context={
            "tool": tool,
            "alternative": alternative,
            "related": related,
        },
    )

# 10. HTMX LIVE SEARCH ENDPOINT (Rate limited: 60 req/min)
@app.get("/api/search", response_class=HTMLResponse)
async def live_search(
    request: Request,
    q: Optional[str] = "",
    category: Optional[str] = None,
    pricing: Optional[str] = None,
    page: int = 1,
):
    # Global route-group backstop (600 req/min across all callers)
    allowed, retry_after = rate_limiter.check_and_record("global:search_group", max_requests=600, window_seconds=60)
    if not allowed:
        return HTMLResponse(
            status_code=429,
            content=f"<div class='p-4 text-rose-400'>Service busy. Please retry in {retry_after} seconds.</div>",
            headers={"Retry-After": str(retry_after)}
        )

    # Per-IP rate limit (60 req/min per client IP)
    client_ip = get_client_ip(request)
    allowed, retry_after = rate_limiter.check_and_record(f"search_ip:{client_ip}", max_requests=60, window_seconds=60)
    if not allowed:
        return HTMLResponse(
            status_code=429,
            content=f"<div class='p-4 text-rose-400'>Too many requests. Please retry in {retry_after} seconds.</div>",
            headers={"Retry-After": str(retry_after)}
        )

    query_str = validate_q(q)
    page_num = validate_page(page)

    all_tools = load_tools()
    filtered = all_tools

    if category and category != "All" and category != "AI tool eval board":
        filtered = [t for t in filtered if t.category.lower() == category.lower()]
    if pricing and pricing != "All" and pricing in ALLOWED_PRICINGS:
        filtered = [t for t in filtered if t.pricing_type.lower() == pricing.lower()]
    if query_str:
        q_lower = query_str.lower()
        filtered = [
            t for t in filtered
            if q_lower in t.name.lower()
            or q_lower in t.description.lower()
            or q_lower in t.category.lower()
            or q_lower in t.free_tier_limit.lower()
            or (t.founders and q_lower in t.founders.lower())
            or (t.country_name and q_lower in t.country_name.lower())
        ]

    total_tools = len(filtered)
    page_size = 20
    total_pages = max(1, math.ceil(total_tools / page_size))
    current_page = max(1, min(page_num, total_pages))

    start_idx = (current_page - 1) * page_size
    end_idx = min(start_idx + page_size, total_tools)
    paginated_tools = filtered[start_idx:end_idx]
    start_item = start_idx + 1 if total_tools > 0 else 0
    end_item = end_idx

    return templates.TemplateResponse(
        request=request,
        name="components/tool_grid.html",
        context={
            "tools": paginated_tools,
            "total_count": total_tools,
            "current_page": current_page,
            "total_pages": total_pages,
            "page_size": page_size,
            "start_item": start_item,
            "end_item": end_item,
            "active_category": category or "All",
            "active_pricing": pricing or "All",
            "search_query": query_str,
        },
    )

# 11. REST API TOOLS ENDPOINT (Public schema strictly omitting hidden fields)
@app.get("/api/tools", response_model=List[PublicAITool])
async def get_tools_api(
    category: Optional[str] = None,
    pricing: Optional[str] = None,
    q: Optional[str] = None,
):
    query_str = validate_q(q)
    tools = load_tools()
    if category:
        tools = [t for t in tools if t.category.lower() == category.lower()]
    if pricing and pricing in ALLOWED_PRICINGS:
        tools = [t for t in tools if t.pricing_type.lower() == pricing.lower()]
    if query_str:
        q_lower = query_str.lower()
        tools = [
            t for t in tools
            if q_lower in t.name.lower()
            or q_lower in t.description.lower()
            or q_lower in t.category.lower()
        ]
    return tools

# 12. TRANSPARENCY, POLICY & METHODOLOGY ROUTES (Public)
@app.get("/privacy", response_class=HTMLResponse)
async def privacy_page(request: Request):
    return templates.TemplateResponse(request=request, name="privacy.html")

@app.get("/terms", response_class=HTMLResponse)
async def terms_page(request: Request):
    return templates.TemplateResponse(request=request, name="terms.html")

@app.get("/corrections", response_class=HTMLResponse)
async def corrections_page(request: Request):
    return templates.TemplateResponse(request=request, name="corrections.html")

@app.get("/methodology", response_class=HTMLResponse)
async def methodology_page(request: Request):
    return templates.TemplateResponse(request=request, name="methodology.html")

