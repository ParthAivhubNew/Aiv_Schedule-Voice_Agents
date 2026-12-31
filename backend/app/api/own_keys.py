"""An organisation's own keys and accounts: ChatGPT, DeepSeek, Tavily, Apollo, its own AI endpoints, Experian and Market Location.

The /connections routes are run by the Outreach team for client organisations, so clients cannot write there. This is the one
narrow door a client's admin can use for its own keys. Every key is tested where the vendor allows it, saved sealed in the
organisation's own rows (group "Own Keys") and never returned."""
import uuid
from typing import Any, Dict, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from app.database import get_db
from app.models.models import Connection
from app.services import own_ai as OA
from app.services.key_validator import validate_api_key
from app.services.secret_box import config_get_secret, open_config, seal_config

router = APIRouter(prefix="/own-keys", tags=["Own keys"])

GROUP = "Own Keys"
KEY_PROVIDERS = {"openai": "OpenAI", "deepseek": "DeepSeek", "tavily": "Tavily", "apollo": "Apollo.io", "google_places": "Google Places",
                 "companies_house": "Companies House"}
BYO_AI = {
    "custom_rest_llm": "Custom Enterprise REST LLM", "azure_ai_gateway": "Azure AI Lead Intelligence", "aws_bedrock_gateway": "AWS Bedrock Pro",
    "google_vertex_ai": "Google Cloud Vertex AI", "private_vllm": "Self-Hosted Private LLM", "custom_reasoner": "Custom Lead Qualification Reasoner",
}
EXPERIAN_HOSTS = {"sandbox": "https://sandbox-uk-api.experian.com", "live": "https://uk-api.experian.com"}
DATA_PROVIDERS = {
    "experian": {"name": "Experian", "required": ["environment", "username", "password", "client_id", "client_secret"], "secret": ["password", "client_secret"]},
    "market_location": {"name": "Market Location", "required": ["base_url", "api_key"], "secret": ["api_key"]},
    "dun_bradstreet": {"name": "Dun & Bradstreet", "required": ["api_key", "api_secret"], "secret": ["api_key", "api_secret"]},
}
DNB_TOKEN_URL = "https://plus.dnb.com/v2/token"


def _admin_only(request: Request) -> None:
    auth = getattr(request.state, "auth", None) or {}
    if not auth.get("is_admin"):
        raise HTTPException(status_code=403, detail="Only an administrator can change keys.")


class KeyRequest(BaseModel):
    api_key: str = ""
    base_url: str = ""
    model: str = ""


class OwnAiRequest(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: str = ""
    context_tokens: int = 0
    keep_key: bool = False  # the key box was left empty because one is already saved


class ModelRequest(BaseModel):
    label: str = ""  # the name people see in the picker
    provider: str = "openai"  # one of own_ai.PROVIDERS
    model: str = ""
    api_key: str = ""
    base_url: str = ""  # "custom" only
    context_tokens: int = 0  # "custom" only
    make_default: bool = False  # company models only
    personal: bool = False  # the person's own model, which only they see and use (any signed-in person may add one)


class DefaultModelRequest(BaseModel):
    id: str = ""  # a model id, or own_ai.BUILT_IN


class DataProviderRequest(BaseModel):
    fields: Dict[str, str] = {}


async def _row(db: AsyncSession, name: str) -> Optional[Connection]:
    rows = (await db.execute(select(Connection).where(Connection.group_name == GROUP))).scalars().all()
    return next((r for r in rows if (r.name or "").lower() == name.lower()), None)


async def _cfg(db: AsyncSession, name: str) -> Dict[str, Any]:
    row = await _row(db, name)
    return open_config(row.config if row and isinstance(row.config, dict) else {})


async def _save(db: AsyncSession, name: str, cfg: Dict[str, Any], secret: str) -> None:
    existing = await _row(db, name)
    masked = "••••" + secret[-4:] if secret else None
    if existing:
        existing.status, existing.api_key_masked, existing.config = "connected", masked, seal_config(cfg)
    else:
        db.add(Connection(id="c_" + uuid.uuid4().hex[:12], group_name=GROUP, name=name, status="connected", api_key_masked=masked, config=seal_config(cfg)))
    await db.commit()


async def _remove(db: AsyncSession, name: str) -> None:
    row = await _row(db, name)
    if row:
        await db.delete(row)
        await db.commit()


@router.get("")
async def status(db: AsyncSession = Depends(get_db)):
    """What this organisation has saved itself. Never returns a key."""
    out: Dict[str, Any] = {"keys": {}, "byo": {}, "data": {}, "ai": {}}
    mine = await _cfg(db, OA.NAME)
    out["ai"] = {"connected": bool(mine.get("base_url")), "base_url": mine.get("base_url", ""), "model": mine.get("model", ""),
                 "context_tokens": mine.get("context_tokens") or 0, "has_key": bool(config_get_secret(mine, "api_key"))}
    for pid, name in KEY_PROVIDERS.items():
        out["keys"][pid] = bool(config_get_secret(await _cfg(db, name), "api_key"))
    for bid, name in BYO_AI.items():
        cfg = await _cfg(db, name)
        out["byo"][bid] = {"connected": bool(cfg.get("api_key")), "base_url": cfg.get("base_url", ""), "model": cfg.get("model", "")}
    for pid, meta in DATA_PROVIDERS.items():
        cfg = await _cfg(db, meta["name"])
        ok = bool(cfg.get("saved"))
        out["data"][pid] = {"connected": ok, "verified": bool(ok and cfg.get("verified")),
                            "fields": {k: v for k, v in cfg.items() if k in meta["required"] and k not in meta["secret"]} if ok else {}}
    return out


@router.post("/key/{provider}", dependencies=[Depends(_admin_only)])
async def save_key(provider: str, req: KeyRequest, db: AsyncSession = Depends(get_db)):
    name = KEY_PROVIDERS.get((provider or "").lower())
    if not name:
        raise HTTPException(status_code=404, detail="Unknown provider.")
    key = (req.api_key or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="Paste your API key first.")
    res = await validate_api_key(provider=name, api_key=key)
    if not res.get("valid"):
        raise HTTPException(status_code=400, detail=res.get("error") or f"{name} did not accept this key.")
    await _save(db, name, {"provider": name, "api_key": key}, key)
    return {"success": True, "details": res.get("details") or "Key checked and saved."}


@router.post("/key/{provider}/test", dependencies=[Depends(_admin_only)])
async def test_key(provider: str, req: KeyRequest, db: AsyncSession = Depends(get_db)):
    name = KEY_PROVIDERS.get((provider or "").lower())
    if not name:
        raise HTTPException(status_code=404, detail="Unknown provider.")
    key = (req.api_key or "").strip() or config_get_secret(await _cfg(db, name), "api_key")
    if not key:
        raise HTTPException(status_code=400, detail="There is no key to test.")
    res = await validate_api_key(provider=name, api_key=key)
    if not res.get("valid"):
        raise HTTPException(status_code=400, detail=res.get("error") or f"{name} did not accept this key.")
    return {"success": True, "details": res.get("details") or "The key works."}


@router.delete("/key/{provider}", dependencies=[Depends(_admin_only)])
async def remove_key(provider: str, db: AsyncSession = Depends(get_db)):
    name = KEY_PROVIDERS.get((provider or "").lower())
    if not name:
        raise HTTPException(status_code=404, detail="Unknown provider.")
    await _remove(db, name)
    return {"success": True}


@router.post("/ai", dependencies=[Depends(_admin_only)])
async def save_own_ai(req: OwnAiRequest, db: AsyncSession = Depends(get_db)):
    """The organisation's own AI model, any OpenAI-style endpoint. The address is checked for safety, then one small real request is sent with the
    model name and key, and only then is it saved (the key sealed, never returned). The model name and the key may be left empty."""
    base = OA.base_of(req.base_url)
    why = await OA.address_problem(base) or OA.context_problem(req.context_tokens)
    if why:
        raise HTTPException(status_code=400, detail=why)
    prev = await _cfg(db, OA.NAME)
    key = (req.api_key or "").strip()
    if not key and req.keep_key and prev.get("base_url") == base:  # a saved key is only ever sent to the address it was saved for
        key = config_get_secret(prev, "api_key")
    model = (req.model or "").strip()[:200]
    res = await OA.probe(base, key, model)
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res["detail"])
    await _save(db, OA.NAME, {"provider": OA.NAME, "api_key": key, "base_url": base, "model": model, "context_tokens": int(req.context_tokens)}, key)
    OA.forget()
    return {"success": True, "details": "Checked and saved. Your AI calls use this model from now on."}


@router.delete("/ai", dependencies=[Depends(_admin_only)])
async def remove_own_ai(db: AsyncSession = Depends(get_db)):
    await _remove(db, OA.NAME)
    OA.forget()
    return {"success": True}


# ── AI models: the company's (an administrator's) and each person's own ─────
def _who(request: Request) -> Dict[str, Any]:
    return getattr(request.state, "auth", None) or {}


def _cfg_of(row: Connection) -> Dict[str, Any]:
    return open_config(row.config if isinstance(row.config, dict) else {})


async def _model_rows(db: AsyncSession) -> list:
    rows = (await db.execute(select(Connection).where(Connection.group_name.in_([GROUP, OA.MODELS_GROUP])))).scalars().all()
    return [r for r in rows if r.group_name == OA.MODELS_GROUP or (r.name or "").lower() == OA.NAME.lower()]


async def _set_default(db: AsyncSession, model_id: str) -> None:
    """Marks one company model as the default and every other as not (so the built-in one is the default when model_id is BUILT_IN)."""
    for r in await _model_rows(db):
        cfg = _cfg_of(r)
        if not cfg.get("owner"):
            r.config = seal_config({**cfg, "is_default": r.id == model_id})
    await db.commit()
    OA.forget()


@router.get("/models")
async def list_models(request: Request):
    """The AI models this person can use: the built-in one, the company's, and their own. A key is never returned."""
    auth = _who(request)
    me = str(auth.get("operator_id") or "")
    rows = OA.visible(await OA.models(), me)
    default = next((m["id"] for m in rows if m["is_default"] and m["usable"]), OA.BUILT_IN)
    return {
        "built_in": OA.BUILT_IN, "default": default, "can_edit": bool(auth.get("is_admin")), "max": OA.MAX_MODELS, "max_personal": OA.MAX_PERSONAL,
        "providers": [{"id": k, "label": v} for k, v in OA.PROVIDERS.items()],
        "models": [{"id": m["id"], "label": m["label"], "provider": m["provider"], "provider_label": OA.PROVIDERS[m["provider"]], "model": m["model"],
                    "base_url": m["base_url"], "context_tokens": m["context_tokens"], "has_key": bool(m["api_key"]), "usable": m["usable"],
                    "personal": bool(m["owner"]), "is_default": m["id"] == default} for m in rows],
    }


@router.post("/models")
async def add_model(req: ModelRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Adds one AI model: a company model (administrators only, everyone can use it) or the person's own (anyone; only they see and use it).
    A known provider needs its key and the model's name; another provider needs its address and context size. One small real request is sent
    first, and only a model that answers is saved (the key sealed, never returned)."""
    auth = _who(request)
    me = str(auth.get("operator_id") or "")
    if req.personal and not me:
        raise HTTPException(status_code=403, detail="Sign in to add your own model.")
    if not req.personal:
        _admin_only(request)
    owner = me if req.personal else ""
    provider = (req.provider or "").strip().lower()
    if provider not in OA.PROVIDERS:
        raise HTTPException(status_code=400, detail="Choose a provider from the list.")
    key, model = (req.api_key or "").strip(), (req.model or "").strip()[:200]
    label = (req.label or "").strip()[:60] or model[:60]
    if not label:
        raise HTTPException(status_code=400, detail="Give the model a name.")
    cfgs = [_cfg_of(r) for r in await _model_rows(db)]
    mine = [c for c in cfgs if str(c.get("owner") or "") == owner]
    limit = OA.MAX_PERSONAL if owner else OA.MAX_MODELS
    if len(mine) >= limit:
        raise HTTPException(status_code=400, detail=f"You can keep up to {limit} models. Remove one first.")
    # A name must be clear in the one list a person picks from: the company's models and their own.
    if label.lower() in {(c.get("label") or "").strip().lower() for c in cfgs if not c.get("owner") or c.get("owner") == owner}:
        raise HTTPException(status_code=400, detail="There is already a model with that name. Use a different name.")
    cfg: Dict[str, Any] = {"kind": provider, "provider": OA.PROVIDERS[provider], "label": label, "model": model, "api_key": key, "owner": owner,
                           "is_default": False}
    if provider == OA.CUSTOM:
        base = OA.base_of(req.base_url)
        why = await OA.address_problem(base) or OA.context_problem(req.context_tokens)
        if why:
            raise HTTPException(status_code=400, detail=why)
        cfg.update(base_url=base, context_tokens=int(req.context_tokens))
        res = await OA.probe(base, key, model)
    else:
        if not key:
            raise HTTPException(status_code=400, detail="Paste your API key first.")
        if not model:
            raise HTTPException(status_code=400, detail="Type the model name, exactly as the provider names it.")
        res = await OA.probe_provider(provider, key, model)
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res["detail"])
    row = Connection(id="aim_" + uuid.uuid4().hex[:12], group_name=OA.MODELS_GROUP, name=f"{label} · {owner}" if owner else label, status="connected",
                     api_key_masked="••••" + key[-4:] if key else None, config=seal_config(cfg))
    db.add(row)
    await db.commit()
    OA.forget()
    if req.make_default and not owner:
        await _set_default(db, row.id)
    return {"success": True, "id": row.id,
            "details": "Checked and saved. Only you can see and use this model." if owner
            else "Checked and saved. It is your company's default model from now on." if req.make_default
            else "Checked and saved. Everyone in your company can pick it on an AI screen."}


@router.post("/models/default", dependencies=[Depends(_admin_only)])
async def set_default_model(req: DefaultModelRequest, db: AsyncSession = Depends(get_db)):
    """Which model answers when a person has not picked one: one of the company's models, or the built-in one. Never a personal model."""
    model_id = (req.id or "").strip()
    if model_id != OA.BUILT_IN and model_id not in {r.id for r in await _model_rows(db) if not _cfg_of(r).get("owner")}:
        raise HTTPException(status_code=404, detail="That model is no longer there.")
    await _set_default(db, model_id)
    return {"success": True, "default": model_id}


@router.delete("/models/{model_id}")
async def remove_model(model_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    """Removes one model and its key: a person removes their own, an administrator the company's. If it was the default, the built-in model
    answers again."""
    auth = _who(request)
    row = next((r for r in await _model_rows(db) if r.id == model_id), None)
    if row:
        owner = str(_cfg_of(row).get("owner") or "")
        if owner and owner != str(auth.get("operator_id") or ""):
            raise HTTPException(status_code=404, detail="That model is no longer there.")
        if not owner:
            _admin_only(request)
        await db.delete(row)
        await db.commit()
        OA.forget()
    return {"success": True}


@router.post("/byo/{ai_id}", dependencies=[Depends(_admin_only)])
async def save_byo(ai_id: str, req: KeyRequest, db: AsyncSession = Depends(get_db)):
    """The organisation's own AI endpoint. The key is tested against the address it gave, then saved sealed."""
    name = BYO_AI.get(ai_id)
    if not name:
        raise HTTPException(status_code=404, detail="Unknown connector.")
    prev = await _cfg(db, name)
    key = (req.api_key or "").strip() or prev.get("api_key", "")
    base = (req.base_url or "").strip()
    if not base.lower().startswith("https://"):
        raise HTTPException(status_code=400, detail="The endpoint address must start with https://")
    if not key:
        raise HTTPException(status_code=400, detail="Paste your API key first.")
    model = (req.model or "").strip()
    res = await validate_api_key(provider=name, api_key=key, base_url=base, model=model or None, force_generic=True)
    if not res.get("valid"):
        raise HTTPException(status_code=400, detail=res.get("error") or "That endpoint did not accept the key.")
    await _save(db, name, {"provider": name, "api_key": key, "base_url": base, "model": model}, key)
    return {"success": True, "details": res.get("details") or "Checked and saved."}


@router.delete("/byo/{ai_id}", dependencies=[Depends(_admin_only)])
async def remove_byo(ai_id: str, db: AsyncSession = Depends(get_db)):
    name = BYO_AI.get(ai_id)
    if not name:
        raise HTTPException(status_code=404, detail="Unknown connector.")
    await _remove(db, name)
    return {"success": True}


@router.post("/data/{provider}", dependencies=[Depends(_admin_only)])
async def save_data_provider(provider: str, req: DataProviderRequest, db: AsyncSession = Depends(get_db)):
    """Experian and Dun & Bradstreet are checked by asking for a token. Market Location gives no public way to check, so it is saved untested."""
    meta = DATA_PROVIDERS.get((provider or "").lower())
    if not meta:
        raise HTTPException(status_code=404, detail="Unknown data provider.")
    prev = await _cfg(db, meta["name"])
    fields = {k: (v or "").strip() for k, v in (req.fields or {}).items() if k in meta["required"]}
    for k in meta["required"]:  # a blank secret keeps the saved one
        if not fields.get(k) and prev.get(k):
            fields[k] = prev[k]
    missing = [k.replace("_", " ") for k in meta["required"] if not fields.get(k)]
    if missing:
        raise HTTPException(status_code=400, detail="Please fill in: " + ", ".join(missing) + ".")
    verified = False
    if meta["name"] == "Experian":
        host = EXPERIAN_HOSTS.get(fields["environment"])
        if not host:
            raise HTTPException(status_code=400, detail="Choose Sandbox or Live.")
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                res = await client.post(f"{host}/oauth2/v1/token", json={k: fields[k] for k in ("username", "password", "client_id", "client_secret")},
                                        headers={"Content-Type": "application/json", "Grant_type": "password"})
            token = "access_token" in res.json() if res.status_code == 200 else False
        except Exception:
            raise HTTPException(status_code=400, detail="Could not reach Experian, or it did not accept these details. Check them and try again.")
        if not token:
            raise HTTPException(status_code=400, detail="Experian did not accept these details. Check the username, password, client ID and client secret.")
        verified = True
    elif meta["name"] == "Dun & Bradstreet":
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                res = await client.post(DNB_TOKEN_URL, json={"grant_type": "client_credentials"}, auth=(fields["api_key"], fields["api_secret"]))
            token = "access_token" in res.json() if res.status_code == 200 else False
        except Exception:
            raise HTTPException(status_code=400, detail="Could not reach Dun & Bradstreet, or it did not accept these details. Check them and try again.")
        if not token:
            raise HTTPException(status_code=400, detail="Dun & Bradstreet did not accept these details. Check the API key and API secret.")
        verified = True
    elif not fields["base_url"].lower().startswith("https://"):
        raise HTTPException(status_code=400, detail="The API address must start with https://")
    secret = next((fields[k] for k in meta["secret"][::-1] if fields.get(k)), "")
    await _save(db, meta["name"], {**fields, "saved": True, "verified": verified, "provider": meta["name"]}, secret)
    return {"success": True, "verified": verified,
            "details": f"Checked with {meta['name']} and saved." if verified else "Saved. Market Location gives no way to check this, so it is not tested."}


@router.delete("/data/{provider}", dependencies=[Depends(_admin_only)])
async def remove_data_provider(provider: str, db: AsyncSession = Depends(get_db)):
    meta = DATA_PROVIDERS.get((provider or "").lower())
    if not meta:
        raise HTTPException(status_code=404, detail="Unknown data provider.")
    await _remove(db, meta["name"])
    return {"success": True}
